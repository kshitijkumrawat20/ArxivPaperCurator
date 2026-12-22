# Landmark papers on EC2 and Colab

Use the production checkout on EC2 with PostgreSQL and OpenSearch already running. Run **one command at a time** in Bash. Stop on errors, keep a current backup and avoid overlapping ingestion jobs. Show each dry run and get explicit approval before the corresponding live write. The commands below assume the [deployment defaults](AWS_DEPLOYMENT.md).

## 1. Prepare a private working directory

Check for an old importer on the host, including container processes. If one is running, confirm its PID and command before sending TERM. Recheck and wait for exit.

```bash
pgrep -af '[i]mport_papers_json'
```

Only for a verified stale process, with approval, run

```bash
read -rp 'Verified importer PID? ' pid && [[ $pid =~ ^[1-9][0-9]*$ ]] && ps -p "$pid" -o args= | grep -q '[i]mport_papers_json' && sudo kill -TERM "$pid"
```

Use a fresh directory per export. Save the printed path. On reconnect, set `RUN` to that same absolute path and recreate the Bash arrays below. The API image contains the tools and curated JSON. One-off containers use the host directory for durable files without restarting `rag-api`.

```bash
cd /home/ubuntu/ArxivPaperCurator
RUN="$HOME/landmarks-$(date -u +%Y%m%dT%H%M%SZ)" && mkdir -m 700 "$RUN" && echo "$RUN"
dc=(docker compose --env-file .env -f compose.yml -f compose.prod.yml)
py=("${dc[@]}" run --rm --no-deps -T --user "$(id -u):$(id -g)" -v "${RUN:?}:/job" api python)
pg=(docker exec rag-postgres psql -X -v ON_ERROR_STOP=1 -U rag_user -d rag_db)
"${dc[@]}" build api
```

## 2. Seed metadata, sync discovery, then export

The preview reads PostgreSQL. Review the missing count and any string-valued `authors`. Legacy strings need separate review before sync because the metadata indexer would split them into characters.

```bash
"${py[@]}" -m tools.seed_landmark_metadata_and_export --seed-only /job/new_ids.txt --batch-size 50 --dry-run
```

After approval, run the seed. Keep the UUID journal for retries and review any fallback IDs. The curated hints lack full authors and abstracts.

```bash
"${py[@]}" -m tools.seed_landmark_metadata_and_export --seed-only /job/new_ids.txt --batch-size 50
```

Review the counts and obtain approval for the full metadata sync. It has no dry-run flag and writes both PostgreSQL checkpoints and OpenSearch metadata. A fresh run directory gives a fresh job ID. Repeat the same sync command if `paused` or after correcting a failure. Wait for `completed` even if the exit code is zero.

```bash
"${pg[@]}" -c "SELECT count(*) AS total, count(*) FILTER (WHERE NOT pdf_processed) AS pending, count(*) FILTER (WHERE json_typeof(authors)='string') AS string_authors FROM public.papers"
curl -fsS http://127.0.0.1:9200/arxiv-papers-metadata/_count
```

```bash
"${py[@]}" -m src.services.metadata_index_sync --job-id "${RUN##*/}" --batch-size 100 --max-batches 100
```

Export **all** pending rows, including existing metadata-only papers. Keep this exact snapshot for the entire Colab run.

```bash
"${py[@]}" -m tools.seed_landmark_metadata_and_export --export-only /job/new_ids.txt --output /job/papers_to_parse.jsonl.gz
gzip -t "$RUN/papers_to_parse.jsonl.gz"
```

## 3. Parse and embed on a Colab T4

From your workstation, replace `arxiv-ec2` with your SSH alias and `RUN_DIR` with the printed absolute directory. Use SCP in both directions. No web upload server is needed. If a temporary **TCP 8088** inbound rule exists, remove it immediately after transfer and stop its server.

```bash
scp arxiv-ec2:RUN_DIR/papers_to_parse.jsonl.gz .
```

1. Upload the file to `My Drive/ArXivPaperCurator/landmarks`. Start with a clean folder per export. In Colab this is `/content/drive/MyDrive/ArXivPaperCurator/landmarks`.
   If a PyMuPDF run already wrote a checkpoint, copy the existing export into a fresh Drive folder and set the notebook's `ROOT` to that folder. The completed EC2 seed and metadata sync can be reused.
2. Open [colab_parse_and_embed.ipynb](../notebooks/colab_parse_and_embed.ipynb), select a T4, allow Drive access and run the cells in order. Keep `INCLUDE_EXISTING_META_ONLY=True` for the full backlog. Set `MAX_PAPERS_THIS_RUN=5` for a smoke test, then `None` for the rest.
   Docling defaults to CUDA with OCR disabled and table structure enabled. Budget tens of seconds to several minutes per PDF as a planning estimate. Time the first five on your T4. The 300-second `PARSE_TIMEOUT_SECONDS` includes worker startup for the group's first paper. Set `DOCLING_DEVICE="cpu"` for CPU parsing if needed. The Docling process exits before Jina takes the GPU. Jina groups similar-length chunks in batches of 64 and reduces the batch size after CUDA OOM.
3. Resume against the same input and folder with one writer. Keep `checkpoint.json`, `done_ids.txt`, `failed_pdfs.jsonl` and both archives together. Review failures. Title/abstract fallbacks get chunks but stay pending in PostgreSQL. Retry them later with a fresh export in a new folder.
4. Once the notebook reports no remaining papers, download both archives together. From their local directory run

```bash
scp parsed_papers_updates.jsonl.gz embedded_chunks.jsonl.gz arxiv-ec2:RUN_DIR/
```

## 4. Apply the paired files on EC2

Validate both archives against PostgreSQL first. Stop for failures, mismatched IDs or unexpected already-processed rows. A known partial retry may skip rows already applied from this exact pair. Do not override newer content with `--force`.

```bash
gzip -t "$RUN/parsed_papers_updates.jsonl.gz" "$RUN/embedded_chunks.jsonl.gz"
"${py[@]}" -m tools.bulk_import_parsed_papers /job/parsed_papers_updates.jsonl.gz --chunks /job/embedded_chunks.jsonl.gz --dry-run
```

After approval, apply PostgreSQL updates. Check that `failed` and `skipped_mismatch` are zero and skips match the preview before validating the chunks.

```bash
"${py[@]}" -m tools.bulk_import_parsed_papers /job/parsed_papers_updates.jsonl.gz --chunks /job/embedded_chunks.jsonl.gz
"${py[@]}" -m tools.bulk_import_embeddings /job/embedded_chunks.jsonl.gz --dry-run
```

The chunk preview validates the local stream only. Omit `--papers` because registration is complete. Rerunning the same file replaces `arxiv_id:chunk_index` documents. Review legacy auto-generated IDs or leftover high indexes from longer previous parses separately. These commands never delete them. After approval, run

```bash
"${py[@]}" -m tools.bulk_import_embeddings /job/embedded_chunks.jsonl.gz
```

## 5. Verify and clean up

The home page's **Papers** number comes from `/api/v1/papers/discover` and counts metadata hits. The increase from 1,048 to 1,073 fits 25 additional discovery documents. Counts alone cannot explain the 43-row gap with PostgreSQL. Expect zero missing curated IDs in the seed preview. Chunk cardinality is approximate, so the last command checks exact PostgreSQL IDs in groups of 100.

```bash
"${py[@]}" -m tools.seed_landmark_metadata_and_export --dry-run
"${pg[@]}" -c 'SELECT count(*) AS total, count(*) FILTER (WHERE pdf_processed) AS parsed, count(*) FILTER (WHERE NOT pdf_processed) AS pending FROM public.papers'
curl -fsS http://127.0.0.1:9200/arxiv-papers-metadata/_count
curl -fsS http://127.0.0.1:9200/arxiv-papers-chunks/_count
curl -fsS http://127.0.0.1:9200/arxiv-papers-chunks/_search -H 'Content-Type: application/json' -d '{"size":0,"aggs":{"papers":{"cardinality":{"field":"arxiv_id"}}}}'
"${pg[@]}" -Atc 'SELECT arxiv_id FROM public.papers' | "${py[@]}" -c 'import sys,itertools; from src.services.opensearch.factory import make_opensearch_client_fresh; s=make_opensearch_client_fresh(); ids=sys.stdin.read().splitlines(); assert ids; print("Missing metadata", sorted(k for b in itertools.batched(ids,100) for k in set(b)-s.get_indexed_metadata_arxiv_ids(b,raise_errors=True))); print("Missing chunks", [k for b in itertools.batched(ids,100) for k,n in s.get_chunk_counts_by_arxiv_ids(b,raise_errors=True).items() if not n])'
```

Compare PostgreSQL `id` with chunk `paper_id` and confirm the exact `arxiv_id` for WavLM and one newly parsed paper. If the run has no new full-text result, choose a successful ID from the paired files manually.

```bash
new_id=$(python3 -c 'import gzip,json,sys,pathlib; p=pathlib.Path(sys.argv[1]); ids=set((p/"new_ids.txt").read_text().splitlines()); print(next(r["arxiv_id"] for r in map(json.loads,gzip.open(p/"parsed_papers_updates.jsonl.gz")) if r["paper_id"] in ids and r["pdf_processed"]))' "$RUN")
[[ $new_id =~ ^[0-9]{4}\.[0-9]{4,5}(v[0-9]+)?$ ]] && "${pg[@]}" -c "SELECT id, arxiv_id, title, pdf_processed, parser_used, length(raw_text) FROM public.papers WHERE arxiv_id IN ('2110.13900v5','$new_id')"
for id in 2110.13900v5 "${new_id:?}"; do curl -fsS "http://127.0.0.1:9200/arxiv-papers-chunks/_doc/${id}:0?_source=arxiv_id,paper_id,title,authors,chunk_index,embedding_model"; echo; done
```

Only after verifying both stores and retaining the Drive copy, confirm removal of each temporary EC2 archive.

```bash
rm -i -- "${RUN:?}/papers_to_parse.jsonl.gz" "$RUN/parsed_papers_updates.jsonl.gz" "$RUN/embedded_chunks.jsonl.gz"
```

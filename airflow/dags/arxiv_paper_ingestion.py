from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import BranchPythonOperator, PythonOperator
from arxiv_ingestion.fetching import fetch_daily_papers, ingestion_branch, refresh_daily_signals, weekend_maintenance
from arxiv_ingestion.indexing import index_papers_hybrid, index_papers_metadata, verify_hybrid_index
from arxiv_ingestion.reporting import generate_daily_report

# Import task functions from separate module
from arxiv_ingestion.setup import setup_environment
# Default DAG arguments
default_args = {
    "owner": "arxiv-curator",
    "depends_on_past": False,
    "start_date": datetime(2025, 8, 8),
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=30),
    "catchup": False,
}

# Create the DAG
dag = DAG(
    "arxiv_paper_ingestion",
    default_args=default_args,
    description="Daily arXiv CS.AI paper pipeline. fetch → store to PostgreSQL → chunk & embed → hybrid OpenSearch indexing",
    schedule="0 6 * * *",  # Daily at 6 AM UTC
    max_active_runs=1,
    catchup=False,
    tags=["arxiv", "papers", "ingestion","hybrid-search", "embeddings", "chunks"],
)

# Task definitions
setup_task = PythonOperator(
    task_id="setup_environment",
    python_callable=setup_environment,
    dag=dag,
)

fetch_task = PythonOperator(
    task_id="fetch_daily_papers",
    python_callable=fetch_daily_papers,
    dag=dag,
)

# retry_task = PythonOperator(
#     task_id="process_failed_pdfs",
#     python_callable=process_failed_pdfs,
#     dag=dag,
# )

index_hybrid_task = PythonOperator(
    task_id="index_papers_hybrid",
    python_callable=index_papers_hybrid,
    dag=dag,
)

index_metadata_task = PythonOperator(
    task_id="index_papers_metadata",
    python_callable=index_papers_metadata,
    dag=dag,
)

report_task = PythonOperator(
    task_id="generate_daily_report",
    python_callable=generate_daily_report,
    dag=dag,
)

cleanup_task = BashOperator(
    task_id="cleanup_temp_files",
    bash_command="""
    echo "Cleaning up temporary files..."
    # Remove PDFs older than 30 days to manage disk space
    find /tmp -name "*.pdf" -type f -mtime +30 -delete 2>/dev/null || true
    echo "Cleanup completed"
    """,
    dag=dag,
)

choose = BranchPythonOperator(task_id="choose_mode", python_callable=ingestion_branch, dag=dag)
maintenance = PythonOperator(task_id="weekend_maintenance", python_callable=weekend_maintenance, dag=dag)
refresh = PythonOperator(task_id="refresh_community_signals", python_callable=refresh_daily_signals, dag=dag)
refresh >> choose >> [setup_task, maintenance]
setup_task >> fetch_task >> [index_metadata_task, index_hybrid_task] >> report_task >> cleanup_task

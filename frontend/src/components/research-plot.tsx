import { memo } from "react";

// Project a smooth two-peak surface into the plane of the page. The opaque
// fill between rows hides the far side of each peak, like an engraved mesh.
function point(i: number, j: number) {
  const u = i / 32 - 1;
  const v = j / 22 - 1;
  const bell = (x: number, y: number) => Math.exp(-(x * x + y * y));
  const height = 145 * bell((u - .3) * 2.55, (v + .25) * 2.2)
    + 78 * bell((u + .43) * 3, (v - .22) * 2.55)
    - 26 * bell((u - .4) * 3.2, (v - .51) * 3.1);
  return [Math.round(10 * (318 + 218 * u - 90 * v)) / 10,
    Math.round(10 * (183 + 33 * u + 59 * v - height)) / 10];
}

const rows = Array.from({ length: 45 }, (_, j) =>
  Array.from({ length: 65 }, (_, i) => point(i, j)),
);

export const ResearchPlot = memo(function ResearchPlot() {
  return (
    <svg className="research-plot" viewBox="0 0 636 284" fill="none" aria-hidden="true">
      <defs>
        <pattern id="atlas-dot" width="17" height="17" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r=".9" fill="currentColor" opacity=".24"/>
        </pattern>
      </defs>
      <rect width="636" height="284" fill="url(#atlas-dot)"/>
      <g stroke="currentColor" strokeWidth=".65" strokeLinejoin="round">
        {rows.slice(1).map((row, j) => (
          <g key={j}>
            <polygon points={[...row, ...rows[j].slice().reverse()].join(" ")}
              fill="var(--canvas)" strokeOpacity=".63"/>
            <path d={row.map((p, i) => `M${p}L${rows[j][i]}`).join("")} strokeOpacity=".55" />
          </g>
        ))}
      </g>
      {[[18,25],[41,16],[56,24],[9,38]].map(([i, j]) => {
        const [x, y] = rows[j][i];
        return (
          <g key={i} transform={`translate(${x} ${y})`} fill="currentColor">
            <circle r="11" opacity=".13" />
            <circle r="5.5" stroke="var(--canvas)" strokeWidth="2.5"/>
          </g>
        );
      })}
    </svg>
  );
});

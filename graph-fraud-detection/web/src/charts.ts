import type { ModelMetrics } from "./types";

const SVG_NS = "http://www.w3.org/2000/svg";

function pointPath(points: Array<{ precision: number; recall: number }>, width: number, height: number): string {
  return points
    .filter((point) => Number.isFinite(point.precision) && Number.isFinite(point.recall))
    .sort((a, b) => a.recall - b.recall)
    .map((point, index) => {
      const x = 48 + point.recall * (width - 72);
      const y = 18 + (1 - point.precision) * (height - 54);
      return `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

export function renderPrecisionRecallChart(container: HTMLElement, metrics: ModelMetrics): void {
  const width = Math.max(320, container.clientWidth || 520);
  const height = 250;
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-labelledby", "pr-chart-title pr-chart-description");
  svg.classList.add("pr-chart");
  svg.innerHTML = `
    <title id="pr-chart-title">Precision and recall comparison</title>
    <desc id="pr-chart-description">The graph-enhanced and row-only model precision-recall curves on the synthetic future holdout.</desc>
    <line class="chart-axis" x1="48" y1="${height - 36}" x2="${width - 24}" y2="${height - 36}"></line>
    <line class="chart-axis" x1="48" y1="18" x2="48" y2="${height - 36}"></line>
    <text class="chart-label" x="${width / 2}" y="${height - 7}" text-anchor="middle">Recall</text>
    <text class="chart-label" x="14" y="${height / 2}" text-anchor="middle" transform="rotate(-90 14 ${height / 2})">Precision</text>
    <text class="chart-tick" x="48" y="${height - 20}" text-anchor="middle">0</text>
    <text class="chart-tick" x="${width - 24}" y="${height - 20}" text-anchor="middle">100%</text>
    <text class="chart-tick" x="38" y="${height - 33}" text-anchor="end">0</text>
    <text class="chart-tick" x="38" y="23" text-anchor="end">100%</text>
  `;

  metrics.models.forEach((model) => {
    const path = document.createElementNS(SVG_NS, "path");
    path.setAttribute("d", pointPath(model.pr_curve, width, height));
    path.setAttribute("class", `pr-line pr-line--${model.model_id}`);
    svg.append(path);
  });
  container.replaceChildren(svg);
}


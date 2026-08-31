import cytoscape, {
  type Core,
  type EdgeSingular,
  type ElementDefinition,
  type StylesheetCSS,
  type StylesheetStyle,
} from "cytoscape";
import fcose from "cytoscape-fcose";

import type { CaseDocument, GraphFilters, GraphLayer } from "./types";

cytoscape.use(fcose);

let activeGraph: Core | null = null;

const nodeShapes: Record<string, string> = {
  account: "ellipse",
  device: "round-rectangle",
  token: "hexagon",
  ip: "diamond",
  address: "rectangle",
  merchant: "octagon",
  terminal: "rectangle",
  beneficiary: "triangle",
  transaction: "ellipse",
};

const nodeColors: Record<string, string> = {
  account: "#4f74e8",
  device: "#7b61d8",
  token: "#159c94",
  ip: "#718096",
  address: "#d39a2c",
  merchant: "#2f9d71",
  terminal: "#2f9d71",
  beneficiary: "#e67a3f",
  transaction: "#f7f4ec",
};

const layerColors: Record<GraphLayer, string> = {
  identity: "#6958ca",
  money_flow: "#20936b",
  behavior: "#d18b2c",
};

export interface GraphMountOptions {
  onSelect: (kind: "node" | "edge" | "background", identifier?: string) => void;
}

export function mountGraph(
  container: HTMLElement,
  document: CaseDocument,
  filters: GraphFilters,
  options: GraphMountOptions,
): Core {
  activeGraph?.destroy();

  const snapshot = document.snapshots?.[filters.snapshotIndex];
  const snapshotEdges = snapshot ? new Set(snapshot.visible_edge_ids) : null;
  const retainedPathIds = filters.corrected && document.counterfactual
    ? new Set(document.counterfactual.evidence_path_ids)
    : null;
  const evidencePaths = retainedPathIds
    ? document.evidence_paths.filter((path) => retainedPathIds.has(path.path_id))
    : document.evidence_paths;
  const evidenceEdges = new Set(evidencePaths.flatMap((path) => path.edge_ids));
  const evidenceNodes = new Set(evidencePaths.flatMap((path) => path.node_ids));
  const rejectedEdge = filters.corrected ? document.counterfactual?.edge_id : undefined;

  const visibleEdges = document.edges.filter((edge) => {
    return (
      filters.layers.has(edge.graph_layer) &&
      edge.confidence >= filters.confidence &&
      edge.id !== rejectedEdge &&
      (!snapshotEdges || snapshotEdges.has(edge.id)) &&
      (!filters.evidenceOnly || evidenceEdges.has(edge.id))
    );
  });
  const visibleNodeIds = new Set(
    visibleEdges.flatMap((edge) => [edge.source, edge.target]).concat(document.focal_transaction_id),
  );
  if (snapshot) {
    snapshot.visible_node_ids.forEach((id) => visibleNodeIds.add(id));
  }

  const elements: ElementDefinition[] = [
    ...document.nodes
      .filter((node) => visibleNodeIds.has(node.id))
      .map((node) => ({
        group: "nodes" as const,
        data: {
          ...node,
          color: nodeColors[node.entity_type] ?? "#718096",
          shape: nodeShapes[node.entity_type] ?? "ellipse",
        },
        position: node.position,
        classes: [
          node.is_focal ? "focal" : "",
          evidenceNodes.has(node.id) ? "evidence" : "",
          node.known_risk_at_decision ? "known-risk" : "",
        ]
          .filter(Boolean)
          .join(" "),
      })),
    ...visibleEdges.map((edge) => ({
      group: "edges" as const,
      data: {
        ...edge,
        color: layerColors[edge.graph_layer],
        width: Math.min(3, 0.8 + edge.decayed_weight * 1.4),
      },
      classes: [
        evidenceEdges.has(edge.id) ? "evidence" : "",
        edge.resolution_method === "probabilistic" ? "inferred" : "",
      ]
        .filter(Boolean)
        .join(" "),
    })),
  ];

  const styles: Array<StylesheetCSS | StylesheetStyle> = [
    {
      selector: "node",
      style: {
        "background-color": "data(color)",
        shape: "data(shape)" as cytoscape.Css.NodeShape,
        label: "",
        color: "#243347",
        "font-size": 9,
        "font-weight": 500,
        "text-valign": "bottom",
        "text-margin-y": 5,
        "text-background-color": "#f7f4ec",
        "text-background-opacity": 0.9,
        "text-background-padding": "2px",
        width: 16,
        height: 16,
        opacity: 0.62,
        "border-width": 0,
        "overlay-opacity": 0,
        "overlay-padding": 8,
      },
    },
    {
      selector: "node.evidence",
      style: {
        label: "data(label)",
        width: 19,
        height: 19,
        opacity: 1,
      },
    },
    {
      selector: "node.focal",
      style: {
        label: "data(label)",
        width: 26,
        height: 26,
        opacity: 1,
        "border-width": 3,
        "border-color": "#15293d",
        "border-opacity": 1,
      },
    },
    {
      selector: "node.known-risk",
      style: {
        "border-width": 2,
        "border-color": "#c84f4f",
      },
    },
    {
      selector: "node:selected",
      style: {
        label: "data(label)",
        opacity: 1,
        "border-width": 3,
        "border-color": "#edb73b",
      },
    },
    {
      selector: "edge",
      style: {
        width: "data(width)",
        "line-color": "data(color)",
        "target-arrow-color": "data(color)",
        "target-arrow-shape": (element: EdgeSingular) =>
          element.data("directed") ? "triangle" : "none",
        "curve-style": "bezier",
        opacity: 0.2,
        "arrow-scale": 0.58,
        "overlay-opacity": 0,
      },
    },
    {
      selector: "edge.inferred",
      style: {
        "line-style": "dashed",
      },
    },
    {
      selector: "edge.evidence",
      style: {
        opacity: 0.96,
        width: 2.8,
        "z-index": 20,
      },
    },
    {
      selector: "edge:selected",
      style: {
        opacity: 1,
        width: 4,
      },
    },
  ];

  activeGraph = cytoscape({
    container,
    elements,
    style: styles,
    wheelSensitivity: 0.2,
    minZoom: 0.25,
    maxZoom: 2.4,
    boxSelectionEnabled: false,
  });

  const layoutOptions = {
    name: "fcose",
    animate: false,
    randomize: false,
    fit: true,
    padding: 44,
    quality: "default",
    nodeSeparation: 68,
    idealEdgeLength: 76,
    gravity: 0.35,
    numIter: 1_200,
  };
  activeGraph.layout(layoutOptions as cytoscape.LayoutOptions).run();

  activeGraph.on("tap", "node", (event) => options.onSelect("node", event.target.id()));
  activeGraph.on("tap", "edge", (event) => options.onSelect("edge", event.target.id()));
  activeGraph.on("tap", (event) => {
    if (event.target === activeGraph) options.onSelect("background");
  });
  return activeGraph;
}

export function fitGraph(): void {
  activeGraph?.fit(undefined, 38);
}

export function focusGraphElement(identifier: string): void {
  if (!activeGraph) return;
  const element = activeGraph.getElementById(identifier);
  if (element.empty()) return;
  activeGraph.elements().unselect();
  element.select();
  activeGraph.animate({ center: { eles: element }, zoom: Math.max(activeGraph.zoom(), 1.15) });
}

export function clearGraphSelection(): void {
  activeGraph?.elements().unselect();
}

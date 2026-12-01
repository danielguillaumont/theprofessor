import Graph from "graphology";
import { useEffect, useMemo, useRef, useState } from "react";
import Sigma, { DEFAULT_STYLES } from "sigma";

import type { GraphOut, RouteOut } from "./api";
import { nodeColor, theme } from "./theme";

interface Props {
  data: GraphOut;
  routes: RouteOut[];
  active: string;
  fixed: ReadonlySet<string>;
  onEdgeClick: (edgeId: string) => void;
}

const STEP_MS = 170; // delay between revealing successive edges of a new route
const GHOST_MS = 1100; // how long the abandoned route stays visible

/** "ADA.ALDER@CORP.TEST" -> "ADA.ALDER"; "DC01.CORP.TEST" -> "DC01"; "CORP.TEST" -> "CORP". */
export const shortName = (name: string): string =>
  name.includes("@") ? name.split("@")[0] : name.split(".")[0];

/** Sigma.js view of the planning graph. Re-routes animate edge by edge. */
export function GraphView({ data, routes, active, fixed, onEdgeClick }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const graphRef = useRef<Graph | null>(null);
  const clickRef = useRef(onEdgeClick);
  clickRef.current = onEdgeClick;

  const activeEdges = useMemo(
    () => routes.find((r) => r.persona === active)?.path?.edges ?? [],
    [routes, active],
  );
  const routeKey = activeEdges.join("|");
  const [revealed, setRevealed] = useState(0);
  const [ghost, setGhost] = useState<string[]>([]);
  const previous = useRef<string[]>([]);

  // Build the graphology graph and the Sigma renderer once per dataset.
  useEffect(() => {
    if (!container.current) return;
    const g = new Graph({ multi: true, type: "directed" });
    for (const n of data.nodes) {
      g.addNode(n.id, {
        x: n.x,
        y: n.y,
        label: n.id === "T0" ? "TIER ZERO" : shortName(n.name),
        color: nodeColor(n.kind, n.tier_zero),
        size: 2,
      });
    }
    for (const e of data.edges) {
      g.addDirectedEdgeWithKey(e.id, e.src, e.dst, { color: theme.cyanDim, size: 0.6 });
    }
    graphRef.current = g;
    const renderer = new Sigma(g, container.current, {
      settings: {
        enableEdgeEvents: true,
        itemSizesReference: "screen",
        stagePadding: 70,
        labelDensity: 0.5,
        labelRenderedSizeThreshold: 4,
      },
      styles: {
        nodes: [DEFAULT_STYLES.nodes, { labelColor: theme.ink, labelFont: "Courier Prime" }],
        edges: DEFAULT_STYLES.edges,
      },
    });
    renderer.on("clickEdge", ({ edge }) => clickRef.current(edge));
    return () => {
      renderer.kill();
      graphRef.current = null;
    };
  }, [data]);

  // When the active route changes, fade the old one and reveal the new one step by step.
  useEffect(() => {
    const before = previous.current;
    previous.current = activeEdges;
    setGhost(before.filter((e) => !activeEdges.includes(e)));
    setRevealed(0);
    let shown = 0;
    const timer = window.setInterval(() => {
      shown += 1;
      setRevealed(shown);
      if (shown >= activeEdges.length) window.clearInterval(timer);
    }, STEP_MS);
    const clear = window.setTimeout(
      () => setGhost([]),
      GHOST_MS + STEP_MS * activeEdges.length,
    );
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(clear);
    };
    // routeKey captures the route identity; activeEdges is derived from it.
  }, [routeKey]);

  // Paint every node and edge from the current state.
  useEffect(() => {
    const g = graphRef.current;
    if (!g) return;
    const others = new Set(
      routes.filter((r) => r.persona !== active).flatMap((r) => r.path?.edges ?? []),
    );
    const live = new Set(activeEdges.slice(0, revealed));
    const ghostSet = new Set(ghost);
    const hot = new Set<string>();
    g.forEachEdge((edge, _attrs, src, dst) => {
      let color = theme.cyanDim;
      let size = 0.6;
      if (fixed.has(edge)) {
        color = theme.fixed;
        size = 0.4;
      } else if (live.has(edge)) {
        color = theme.red;
        size = 3.2;
        hot.add(src).add(dst);
      } else if (ghostSet.has(edge)) {
        color = theme.vault;
        size = 1.8;
      } else if (others.has(edge)) {
        color = theme.redDim;
        size = 1.4;
      }
      g.mergeEdgeAttributes(edge, { color, size });
    });
    for (const n of data.nodes) {
      const base = n.id === "T0" ? 11 : n.tier_zero ? 5 : n.principal ? 2.4 : 2;
      g.mergeNodeAttributes(n.id, {
        size: hot.has(n.id) ? Math.max(base, 6) : base,
        color: hot.has(n.id) && !n.tier_zero ? theme.red : nodeColor(n.kind, n.tier_zero),
      });
    }
  }, [data, routes, active, fixed, revealed, ghost, activeEdges]);

  return <div ref={container} className="graph" data-testid="graph" />;
}

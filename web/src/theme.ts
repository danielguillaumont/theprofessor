// Blueprint at night (BUILD_PLAN §9): deep navy, thin cyan grid, red only for attacker routes.
export const theme = {
  navy: "#0a1428",
  panel: "#0f1d38",
  grid: "rgba(94, 200, 255, 0.07)",
  cyan: "#5ec8ff",
  cyanDim: "rgba(94, 200, 255, 0.16)",
  ink: "#d6ecff",
  muted: "#7c97b8",
  red: "#ff3b3b",
  redDim: "rgba(255, 59, 59, 0.28)",
  fixed: "#2a3a55",
  vault: "#f2f8ff",
};

export const nodeColor = (kind: string, tierZero: boolean): string => {
  if (tierZero) return theme.vault;
  switch (kind) {
    case "User":
    case "AZUser":
      return "#6fb6e0";
    case "Computer":
      return "#4d8fbf";
    case "Group":
    case "AZGroup":
      return "#3c6c96";
    default:
      return "#2f5577";
  }
};

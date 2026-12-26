// The page's three lists. An ended visit is final, so it is listed apart from
// those still following a clinic (#252).
export function projectDashboardVisits(visits) {
  return {
    drafts: visits.filter((visit) => visit.state === "draft"),
    running: visits.filter((visit) => visit.state === "active" || visit.state === "stopping"),
    ended: visits.filter((visit) => visit.state === "ended"),
  };
}

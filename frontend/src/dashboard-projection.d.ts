import type { OrganizerVisit } from "./organizer-api.js";

export function projectDashboardVisits(visits: OrganizerVisit[]): {
  drafts: OrganizerVisit[];
  running: OrganizerVisit[];
  ended: OrganizerVisit[];
};

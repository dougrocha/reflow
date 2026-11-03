import { buildsEnabled } from "../builds/gate";

/** Whether decisions can be recorded from this server. The builds switch, and no other: one operator
 *  setting means "this is the owner's machine", and a decision only takes effect through a build, so
 *  a server that cannot build has no use for a recorder. Off, every /api/decisions route is an empty 404. */
export const decisionsEnabled = buildsEnabled;

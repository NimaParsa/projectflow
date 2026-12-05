import type { TransmittalStatus } from "../../api/transmittals";

export const STATUS_COLOR: Record<TransmittalStatus, string> = {
  draft: "default", ready: "processing", sent: "blue", received: "green", closed: "purple", cancelled: "red",
};

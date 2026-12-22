import { z } from "zod";

/** Length is checked here for quick feedback. The server makes the final decision. */
export const newPassword = z
  .string()
  .min(12, "Use at least 12 characters")
  .max(128, "Use at most 128 characters");

import { toast } from "sonner";
import { ApiError } from "./api";

/** Show a clear toast for an API failure, using the server's {detail} message. */
export function notifyError(e: unknown, title?: string) {
  if (e instanceof DOMException && e.name === "AbortError") return;
  const status = e instanceof ApiError ? e.status : 0;
  const message = e instanceof Error ? e.message : "Something went wrong";
  const heading =
    title ??
    (status === 403 ? "Not allowed" : status === 409 ? "Conflict" : status === 422 ? "Please check your input" : "Request failed");
  toast.error(heading, { description: message });
}

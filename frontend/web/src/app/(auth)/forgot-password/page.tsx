import type { Metadata } from "next";

import { EmailRequest } from "@/components/email-request";

export const metadata: Metadata = { title: "Reset your password" };

export default function ForgotPasswordPage() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Reset your password</h1>
      <p className="mb-6 mt-2 text-muted">We will email you a link to choose a new password.</p>
      <EmailRequest path="/auth/forgot-password" submitLabel="Send link" />
    </>
  );
}

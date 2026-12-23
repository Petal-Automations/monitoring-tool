import type { Metadata } from "next";
import Link from "next/link";

import { PublicPage } from "@/components/public-page";

export const metadata: Metadata = {
  title: "Contact",
  description: "How to reach the people behind this WorkPulse AI service.",
};

const link = "rounded font-medium link";

export default function ContactPage() {
  // Read for each request, so the same image works for every operator.
  const email = process.env.CONTACT_EMAIL;
  return (
    <PublicPage title="Contact" intro="Who can help depends on your question.">
      <dl className="max-w-prose space-y-7">
        <div>
          <dt className="text-lg font-semibold tracking-tight">
            Questions about the product, plans or security
          </dt>
          <dd className="mt-1">
            {email ? (
              <>
                Write to{" "}
                <a href={`mailto:${email}`} className={link}>
                  {email}
                </a>
                . Please do not send passwords or records of employees.
              </>
            ) : (
              "The operator of this service has not entered an address yet."
            )}
          </dd>
        </div>
        <div>
          <dt className="text-lg font-semibold tracking-tight">Your employer uses WorkPulse AI</dt>
          <dd className="mt-1">
            Your employer decides what is recorded and answers questions about your records. The
            privacy contact is on your &quot;My work&quot; page after you{" "}
            <Link href="/login" className={link}>
              sign in
            </Link>
            .
          </dd>
        </div>
        <div>
          <dt className="text-lg font-semibold tracking-tight">You cannot sign in</dt>
          <dd className="mt-1">
            <Link href="/forgot-password" className={link}>
              Choose a new password
            </Link>
            , or ask an administrator of your organization.
          </dd>
        </div>
      </dl>
    </PublicPage>
  );
}

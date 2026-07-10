# Phase 7 — Documents & Notifications

> **Status:** ✅ Complete (2026-07-10)
> **Depends on:** Phase 6
> **Scope:** Medium (about 1 week)

## Goal

Digitize the paperwork and make the system proactive. Modern platforms (Transflo,
TruckLogics) live on phone-captured BOL/POD documents and automatic alerts — nobody
checks a screen to discover an expired insurance policy or an unpaid invoice.

## Tasks

### File storage & uploads
- [x] Storage abstraction: local disk in dev, S3-compatible bucket in production
      (e.g. AWS S3 / Cloudflare R2 / MinIO) behind one interface
- [x] `FileObject` model: `filename`, `content_type`, `size`, `storage_key`,
      `uploaded_by`, `company_id`, `created_at`
- [x] `POST /files` multipart upload with type/size limits (PDF, JPG, PNG; max ~10 MB);
      `GET /files/{id}` streams or returns a presigned URL — always company-scoped
- [x] Attach files to entities: trip documents (`bol` / `pod` / `rate_confirmation` /
      `other`), expense receipts, compliance documents (fills the `file_id` left
      in Phase 5), maintenance invoices
- [x] Proof of delivery flow: driver uploads POD photo on segment completion +
      `received_by` name; trip can require POD before it is invoiceable (company setting)

### PDF generation
- [x] Invoice PDF (WeasyPrint or ReportLab): company letterhead block, line items,
      totals, payment terms — `GET /invoices/{id}/pdf`
- [x] Settlement statement PDF for drivers
- [x] Simple BOL PDF generated from trip data (for companies that create their own)

### Notifications
- [x] `Notification` model + `GET /notifications` (in-app feed, mark-as-read)
- [x] Email via SMTP (`fastapi-mail` or `aiosmtplib`); templates for:
  - invoice sent to client (with PDF attached)
  - document expiring in 30/14/7 days (to admins)
  - trip assigned (to driver), trip completed (to dispatcher)
  - invoice overdue reminder (to client, with escalation cadence)
- [x] SMS optional via Twilio behind the same notification interface (config-gated)
- [x] Per-user notification preferences (which events, which channel)

### Background jobs
- [x] Pick a scheduler — recommendation: **APScheduler** in-process now (no extra
      infrastructure), design job functions so they can move to Celery + Redis when scale demands
- [x] Daily jobs: document-expiry scan (Phase 5 data), overdue-invoice flip + reminders
      (Phase 6), maintenance-due scan
- [x] Job run log table so failed jobs are visible (`job_name`, `ran_at`, `status`, `error`)

## Acceptance criteria

- [x] Driver can upload a POD from a phone-sized multipart request; it appears on the trip
      and blocks nothing when the company setting is off, blocks invoicing when on
- [x] Users can only download files belonging to their company (tested)
- [x] Invoice PDF renders with correct totals and is attached to the outgoing email
- [x] Expiry scan produces exactly one notification per document per threshold (no spam on re-runs)
- [x] Killing and restarting the app does not duplicate or lose scheduled jobs

> **Implementation notes:** local-disk storage implemented behind the Storage interface
> (S3 backend slots in via `get_storage`); email uses stdlib SMTP with a dev outbox when
> unconfigured; SMS is a config-gated stub; ReportLab (not WeasyPrint) for PDFs.

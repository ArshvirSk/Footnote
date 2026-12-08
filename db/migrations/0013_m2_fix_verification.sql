-- Migration 0013: Milestone 2 Fix verification, ignore reasons, and manual gap overrides

ALTER TABLE audit_findings
  ADD COLUMN IF NOT EXISTS ignore_reason text,
  ADD COLUMN IF NOT EXISTS verification_result text,
  ADD COLUMN IF NOT EXISTS verification_detail text;

ALTER TABLE gaps
  ADD COLUMN IF NOT EXISTS ignore_reason text,
  ADD COLUMN IF NOT EXISTS manual_override boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS manual_override_reason text,
  ADD COLUMN IF NOT EXISTS verification_result text,
  ADD COLUMN IF NOT EXISTS verification_detail text,
  ADD COLUMN IF NOT EXISTS verification_checked_at timestamptz;

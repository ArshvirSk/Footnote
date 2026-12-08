"use client";

import { useCallback, useEffect, useState, use } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Clock,
  ExternalLink,
  GitCompare,
  Globe,
  HelpCircle,
  Layers,
  Loader2,
  MessageSquare,
  PenTool,
  Save,
  Send,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  contentApi,
  ContentItem,
  getDefaultClientId,
  publishingApi,
  PublishTarget,
  PublicationRecord,
  VersionDiffResponse,
} from "@/lib/api";
import ActionButton from "@/components/ActionButton";
import ActionReceipt, { type ReceiptData } from "@/components/ActionReceipt";

export default function ContentWorkspacePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const resolvedParams = use(params);
  const itemId = resolvedParams.id;

  const [clientId, setClientId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);
  const [actionLoading, setActionLoading] = useState<string | null>(null);

  const [item, setItem] = useState<ContentItem | null>(null);
  const [activeTab, setActiveTab] = useState<"editor" | "claims" | "diff" | "brief" | "publications">("editor");

  // Editor state
  const [editorTitle, setEditorTitle] = useState("");
  const [editorMd, setEditorMd] = useState("");
  const [editorPreview, setEditorPreview] = useState<"split" | "edit" | "preview">("split");

  // Diff state
  const [diffV1, setDiffV1] = useState<number>(1);
  const [diffV2, setDiffV2] = useState<number>(2);
  const [diffData, setDiffData] = useState<VersionDiffResponse | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);

  // Approval modal
  const [showApprovalModal, setShowApprovalModal] = useState(false);
  const [approvalAction, setApprovalAction] = useState<"approve" | "reject" | "request_changes">("approve");
  const [approvalComment, setApprovalComment] = useState("");

  // Claim verification modal
  const [claimModal, setClaimModal] = useState<{
    index: number;
    decision: "verify" | "waive";
    claimText: string;
    sourceText: string;
  } | null>(null);
  const [claimNote, setClaimNote] = useState("");
  const [claimSourceUsed, setClaimSourceUsed] = useState("");

  // Publishing state
  const [publications, setPublications] = useState<PublicationRecord[]>([]);
  const [publishTargets, setPublishTargets] = useState<PublishTarget[]>([]);
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [selectedTargetId, setSelectedTargetId] = useState("");
  const [postStatus, setPostStatus] = useState<"publish" | "draft">("publish");
  const [loadingTargets, setLoadingTargets] = useState(false);

  const loadItem = useCallback(async (cid: string) => {
    try {
      setLoading(true);
      setError(null);
      const [data, pubs] = await Promise.all([
        contentApi.getItem(cid, itemId),
        publishingApi.listPublications(cid, itemId).catch(() => []),
      ]);
      setItem(data);
      setPublications(pubs);
      if (data.current_version) {
        setEditorTitle(data.current_version.title || data.title || "");
        setEditorMd(data.current_version.body_md || "");
      }
      if (data.versions && data.versions.length >= 2) {
        setDiffV1(data.versions[1].version_no);
        setDiffV2(data.versions[0].version_no);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load content workspace");
    } finally {
      setLoading(false);
    }
  }, [itemId]);

  useEffect(() => {
    getDefaultClientId()
      .then((cid) => {
        setClientId(cid);
        return loadItem(cid);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Failed to resolve active client");
        setLoading(false);
      });
  }, [itemId, loadItem]);

  const hasRunningPublication = publications.some(
    (p) => p.status === "running" || p.status === "queued"
  );

  useEffect(() => {
    if (!clientId || !hasRunningPublication) return;
    const timer = setInterval(() => {
      void loadItem(clientId);
    }, 1000);
    return () => clearInterval(timer);
  }, [clientId, hasRunningPublication, loadItem]);

  const handleSaveRevision = async () => {
    if (!clientId) return;
    try {
      setActionLoading("save-version");
      const created = await contentApi.createVersion(clientId, itemId, {
        title: editorTitle,
        body_md: editorMd,
        claims: item?.current_version?.claims || [],
      });
      setReceipt({
        clientId,
        kind: "DO",
        title: `Saved Revision v${created.version_no}`,
        summary: `Saved "${editorTitle}" (${created.word_count} words) as v${created.version_no} and opened an approval gate.`,
        tone: "success",
        changes: [{ label: "Version", before: `v${currentVer?.version_no ?? 1}`, after: `v${created.version_no}` }],
        metrics: [
          { label: "Version", value: `v${created.version_no}` },
          { label: "Words", value: String(created.word_count) },
          { label: "Status", value: created.status },
        ],
      });
      await loadItem(clientId);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save revision");
    } finally {
      setActionLoading(null);
    }
  };

  const handleSubmitClaimDecision = async () => {
    if (!clientId || !currentVer?.id || !claimModal) return;
    const trimmed = claimNote.trim();
    if (trimmed.length < 5) {
      setError("Please enter a verification or waiver note (at least 5 characters).");
      return;
    }
    try {
      setActionLoading("claim-verify");
      setError(null);
      const res = await contentApi.verifyClaim(clientId, itemId, currentVer.id, claimModal.index, {
        decision: claimModal.decision,
        note: trimmed,
        source_used: claimSourceUsed.trim() || undefined,
      });
      setItem((prev) =>
        prev && prev.current_version
          ? {
              ...prev,
              current_version: {
                ...prev.current_version,
                claims: res.claims,
              },
            }
          : prev
      );
      setClaimModal(null);
      setClaimNote("");
      setClaimSourceUsed("");
      setReceipt({
        clientId,
        kind: res.new_status === "verified" ? "DO" : "MARK",
        title:
          res.new_status === "verified"
            ? `Claim #${res.claim_index + 1} Verified`
            : `Claim #${res.claim_index + 1} Waived with Reason`,
        summary: `Persisted by ${res.verified_by}. ${res.unverified_remaining} claim(s) remaining before signoff.`,
        tone: res.unverified_remaining === 0 ? "success" : "info",
        changes: [
          {
            label: `Claim #${res.claim_index + 1}`,
            before: res.previous_status,
            after: res.new_status,
          },
        ],
        metrics: [
          { label: "Verified By", value: res.verified_by },
          { label: "Source Used", value: res.source_used || claimModal.sourceText },
          { label: "Remaining Unverified", value: String(res.unverified_remaining) },
          { label: "Note", value: res.verification_note },
        ],
      });
      await loadItem(clientId);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to persist claim verification");
    } finally {
      setActionLoading(null);
    }
  };

  const handleLoadDiff = async () => {
    if (!clientId) return;
    try {
      setDiffLoading(true);
      const res = await contentApi.diffVersions(clientId, itemId, diffV1, diffV2);
      setDiffData(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to compute version diff");
    } finally {
      setDiffLoading(false);
    }
  };

  const handleDecideApproval = async () => {
    if (!clientId || !item?.current_version?.approval_id) return;
    try {
      setActionLoading("approval-action");
      const res = await contentApi.actionApproval(
        clientId,
        item.current_version.approval_id,
        approvalAction,
        approvalComment || undefined
      );
      setItem((prev) =>
        prev
          ? {
              ...prev,
              status: res.new_status === "approved" ? "approved" : "in_review",
              current_version: prev.current_version
                ? {
                    ...prev.current_version,
                    approval_status: res.new_status,
                  }
                : prev.current_version,
            }
          : prev
      );
      setShowApprovalModal(false);
      setApprovalComment("");
      setReceipt({
        clientId,
        kind: "DO",
        title: `Approval Gate: ${approvalAction.replace("_", " ").toUpperCase()}`,
        summary: `Updated "${item.title}" to status "${res.new_status}".`,
        tone: approvalAction === "approve" ? "success" : "info",
        changes: [{ label: "Item Status", before: item.status, after: res.new_status }],
      });
      await loadItem(clientId);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to decide approval");
    } finally {
      setActionLoading(null);
    }
  };

  const openPublishModal = async () => {
    if (!clientId) return;
    try {
      setLoadingTargets(true);
      const targets = await publishingApi.listTargets(clientId);
      setPublishTargets(targets);
      const defaultT = targets.find((t) => t.is_default) || targets[0];
      if (defaultT) setSelectedTargetId(defaultT.id);
      setShowPublishModal(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load publishing targets");
    } finally {
      setLoadingTargets(false);
    }
  };

  const executePublish = async () => {
    if (!clientId) return;
    try {
      setActionLoading("publish");
      setError(null);
      const res = await publishingApi.publishItem(clientId, itemId, {
        target_id: selectedTargetId || undefined,
        post_status: postStatus,
      });
      setShowPublishModal(false);
      setReceipt({
        clientId,
        kind: "DO",
        title: "Publication Dispatched",
        summary: res.message || `Published content item (ID: ${res.publication_id.slice(0, 8)}, status: ${res.status}).`,
        tone: "success",
        metrics: [
          { label: "Publication ID", value: res.publication_id.slice(0, 8) },
          { label: "Target ID", value: res.target_id.slice(0, 8) },
          { label: "Status", value: res.status },
        ],
      });
      await loadItem(clientId);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Publish blocked: Ensure version approval gate is signed off.");
    } finally {
      setActionLoading(null);
    }
  };

  if (loading && !item) {
    return (
      <div className="h-96 flex flex-col items-center justify-center text-slate-400 gap-3">
        <Loader2 className="w-8 h-8 animate-spin text-slate-600" />
        <span className="text-sm font-medium">Loading content item & versions...</span>
      </div>
    );
  }

  const currentVer = item?.current_version;
  const isApproved = item?.status === "approved";
  const isPublished = item?.status === "published";
  const pendingApproval = currentVer?.approval_status === "pending";
  const claimsList = currentVer?.claims || [];
  const unverifiedClaimsCount = claimsList.filter(
    (c) => !["verified", "waived"].includes(String(c?.status || "").toLowerCase())
  ).length;

  return (
    <div className="space-y-6 w-full pb-12">
      {/* Top Breadcrumb & Status Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-200">
        <div className="flex items-center gap-3">
          <Link
            href="/ops/content#pipeline"
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-slate-900 hover:bg-slate-50 transition"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold text-slate-900 leading-tight">
                {item?.title || "Content Item"}
              </h1>
              <span
                className={`text-xs font-semibold px-2 py-0.5 rounded capitalize ${
                  item?.status === "approved"
                    ? "bg-emerald-100 text-emerald-800"
                    : item?.status === "published"
                    ? "bg-blue-100 text-blue-800"
                    : item?.status === "in_review"
                    ? "bg-amber-100 text-amber-800"
                    : "bg-slate-100 text-slate-700"
                }`}
              >
                {item?.status?.replace("_", " ")}
              </span>
              {currentVer && (
                <span className="text-xs font-mono bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded border border-slate-200">
                  v{currentVer.version_no} ({currentVer.author_kind})
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 mt-0.5 flex flex-wrap items-center gap-1.5">
              <span>What this page is for: edit drafts, verify factual claims, clear signoff gates, and publish approved pages.</span>
              <span>&bull; Type: <span className="font-medium text-slate-700 uppercase">{item?.type}</span></span>
              <span>&bull; Slug: <code className="text-slate-600">/{item?.slug || "pending"}</code></span>
              <Link
                href="/methodology"
                title="How grounded content & claim gates work"
                className="inline-flex items-center gap-0.5 text-slate-400 hover:text-slate-700"
              >
                <HelpCircle className="w-3.5 h-3.5" />
                <span>?</span>
              </Link>
            </p>
          </div>
        </div>

        {/* Action button bar */}
        <div className="flex items-center gap-2">
          {pendingApproval && (
            <button
              type="button"
              onClick={() => {
                setApprovalAction("approve");
                setShowApprovalModal(true);
              }}
              className="inline-flex items-center px-3.5 py-1.5 bg-emerald-600 text-white rounded-lg text-xs font-medium hover:bg-emerald-700 shadow-sm transition"
            >
              <ShieldCheck className="w-3.5 h-3.5 mr-1.5" />
              Review Signoff Gate{unverifiedClaimsCount > 0 ? ` (${unverifiedClaimsCount} unverified)` : ""}
            </button>
          )}

          {isApproved && (
            <button
              type="button"
              onClick={openPublishModal}
              disabled={actionLoading === "publish"}
              className="inline-flex items-center px-3.5 py-1.5 bg-slate-900 text-white rounded-lg text-xs font-medium hover:bg-slate-800 shadow-sm transition disabled:opacity-50"
            >
              {actionLoading === "publish" ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin mr-1.5" />
              ) : (
                <Send className="w-3.5 h-3.5 mr-1.5" />
              )}
              Choose Target & Publish
            </button>
          )}

          {isPublished && item?.published_url && (
            <div className="flex items-center gap-2">
              <a
                href={item.published_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center px-3.5 py-1.5 bg-blue-50 text-blue-700 border border-blue-200 rounded-lg text-xs font-medium hover:bg-blue-100 shadow-2xs transition"
              >
                <ExternalLink className="w-3.5 h-3.5 mr-1.5" />
                View Live URL
              </a>
              {publications[0]?.jsonld_verified && publications[0]?.canonical_verified ? (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 bg-emerald-50 px-2 py-1 rounded-md border border-emerald-200">
                  <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Live & Schema Verified
                </span>
              ) : publications[0]?.status === "running" ? (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-700 bg-blue-50 px-2 py-1 rounded-md border border-blue-200">
                  <Clock className="w-3 h-3 text-blue-600 animate-pulse" /> Verifying Live Status
                </span>
              ) : null}
            </div>
          )}
        </div>
      </div>

      {/* Execution Receipt */}
      <ActionReceipt receipt={receipt} onClose={() => setReceipt(null)} />

      {error && (
        <div className="bg-rose-50 border border-rose-200 text-rose-800 px-4 py-2.5 rounded-xl text-xs flex items-center justify-between shadow-2xs animate-in fade-in">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-rose-600 flex-shrink-0" />
            <span>{error}</span>
          </div>
          <button onClick={() => setError(null)} className="text-rose-600 hover:text-rose-800">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Tab Navigation */}
      <div className="flex items-center space-x-1 border-b border-slate-200 text-xs font-medium">
        <button
          onClick={() => setActiveTab("editor")}
          className={`px-4 py-2.5 border-b-2 transition flex items-center gap-1.5 ${
            activeTab === "editor"
              ? "border-slate-900 text-slate-900 font-semibold"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <PenTool className="w-3.5 h-3.5" />
          Draft Editor & Preview
        </button>

        <button
          onClick={() => setActiveTab("claims")}
          className={`px-4 py-2.5 border-b-2 transition flex items-center gap-1.5 ${
            activeTab === "claims"
              ? "border-slate-900 text-slate-900 font-semibold"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <ShieldCheck className="w-3.5 h-3.5" />
          Claims & Grounding ({currentVer?.claims?.length || 0})
        </button>

        <button
          onClick={() => {
            setActiveTab("diff");
            if (!diffData && item?.versions && item.versions.length >= 2) {
              handleLoadDiff();
            }
          }}
          className={`px-4 py-2.5 border-b-2 transition flex items-center gap-1.5 ${
            activeTab === "diff"
              ? "border-slate-900 text-slate-900 font-semibold"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <GitCompare className="w-3.5 h-3.5" />
          Version Diff ({item?.versions?.length || 1} versions)
        </button>

        <button
          onClick={() => setActiveTab("brief")}
          className={`px-4 py-2.5 border-b-2 transition flex items-center gap-1.5 ${
            activeTab === "brief"
              ? "border-slate-900 text-slate-900 font-semibold"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <Layers className="w-3.5 h-3.5" />
          Grounding Brief
        </button>

        <button
          onClick={() => setActiveTab("publications")}
          className={`px-4 py-2.5 border-b-2 transition flex items-center gap-1.5 ${
            activeTab === "publications"
              ? "border-slate-900 text-slate-900 font-semibold"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <Globe className="w-3.5 h-3.5" />
          Publications & Verification ({publications.length})
        </button>
      </div>

      {/* TAB 1: DRAFT EDITOR */}
      {activeTab === "editor" && (
        <div className="space-y-4">
          {/* Metadata bar */}
          <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 flex flex-wrap items-center justify-between gap-4 text-xs text-slate-600">
            <div className="flex items-center gap-4">
              <span>
                <strong>Words:</strong> {currentVer?.word_count || 0}
              </span>
              <span>
                <strong>Est. Read:</strong> {currentVer?.reading_time_min || 0} min
              </span>
              <span>
                <strong>Author:</strong>{" "}
                <span className="capitalize">{currentVer?.author_kind || "agent"}</span>
              </span>
              <span>
                <strong>Gate Status:</strong>{" "}
                <span
                  className={`font-semibold capitalize ${
                    currentVer?.approval_status === "approved"
                      ? "text-emerald-700"
                      : "text-amber-700"
                  }`}
                >
                  {currentVer?.approval_status || "pending"}
                </span>
              </span>
            </div>

            <div className="flex items-center gap-2">
              <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
                <button
                  onClick={() => setEditorPreview("edit")}
                  className={`px-2.5 py-1 rounded text-xs font-medium ${
                    editorPreview === "edit" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Edit
                </button>
                <button
                  onClick={() => setEditorPreview("split")}
                  className={`px-2.5 py-1 rounded text-xs font-medium ${
                    editorPreview === "split" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Split
                </button>
                <button
                  onClick={() => setEditorPreview("preview")}
                  className={`px-2.5 py-1 rounded text-xs font-medium ${
                    editorPreview === "preview" ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Preview
                </button>
              </div>

              <ActionButton
                label="Save Revision (New Version)"
                kind="DO"
                variant="primary"
                size="sm"
                busy={actionLoading === "save-version"}
                icon={<Save className="w-3.5 h-3.5" />}
                whatThisDoes="Creates a new immutable draft version from your Markdown edits and re-opens the approval gate."
                onPreview={
                  clientId
                    ? () =>
                        contentApi.previewCreateVersion(clientId, itemId, {
                          title: editorTitle,
                          body_md: editorMd,
                          claims: item?.current_version?.claims || [],
                        })
                    : undefined
                }
                onRun={handleSaveRevision}
              />
            </div>
          </div>

          {/* Title editor */}
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Article Title</label>
            <input
              type="text"
              value={editorTitle}
              onChange={(e) => setEditorTitle(e.target.value)}
              className="w-full px-3.5 py-2 border border-slate-200 rounded-xl text-base font-semibold focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
            />
          </div>

          {/* Editor split/single pane */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {(editorPreview === "split" || editorPreview === "edit") && (
              <div className="flex flex-col">
                <div className="text-xs font-semibold text-slate-500 mb-1 flex items-center justify-between">
                  <span>MARKDOWN SOURCE</span>
                  <span>{editorMd.length} characters</span>
                </div>
                <textarea
                  rows={26}
                  value={editorMd}
                  onChange={(e) => setEditorMd(e.target.value)}
                  className="w-full p-4 border border-slate-200 rounded-xl font-mono text-xs leading-relaxed focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900 resize-y shadow-2xs"
                />
              </div>
            )}

            {(editorPreview === "split" || editorPreview === "preview") && (
              <div className="flex flex-col">
                <div className="text-xs font-semibold text-slate-500 mb-1 flex items-center justify-between">
                  <span>FORMATTED PREVIEW</span>
                  <span>HTML rendering</span>
                </div>
                <div className="p-6 border border-slate-200 rounded-xl bg-white overflow-y-auto max-h-[600px] shadow-2xs prose prose-sm max-w-none text-slate-800">
                  <h1 className="text-2xl font-bold mb-4 text-slate-900">{editorTitle}</h1>
                  <div className="whitespace-pre-wrap font-sans text-sm leading-relaxed space-y-4">
                    {editorMd.split("\n\n").map((para, i) => {
                      if (para.startsWith("# ")) {
                        return (
                          <h1 key={i} className="text-xl font-bold text-slate-900 border-b pb-1">
                            {para.replace("# ", "")}
                          </h1>
                        );
                      }
                      if (para.startsWith("## ")) {
                        return (
                          <h2 key={i} className="text-lg font-bold text-slate-800 mt-4">
                            {para.replace("## ", "")}
                          </h2>
                        );
                      }
                      if (para.startsWith("- ") || para.startsWith("* ")) {
                        return (
                          <ul key={i} className="list-disc pl-5 space-y-1 text-slate-700">
                            {para.split("\n").map((li, j) => (
                              <li key={j}>{li.replace(/^[-*]\s+/, "")}</li>
                            ))}
                          </ul>
                        );
                      }
                      return <p key={i}>{para}</p>;
                    })}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: CLAIMS & CITATIONS */}
      {activeTab === "claims" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-900">Extracted Claims & Sources</h3>
              <p className="text-xs text-slate-500">
                AEO algorithms favor content where every specific claim has an attributable source.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(!currentVer?.claims || currentVer.claims.length === 0) ? (
              <div className="col-span-2 p-8 border border-dashed border-slate-200 rounded-2xl text-center text-slate-400 text-sm">
                No claims extracted yet for this version.
              </div>
            ) : (
              currentVer.claims.map((claim, idx) => (
                <div
                  key={idx}
                  className="bg-white p-4 border border-slate-200 rounded-xl shadow-2xs flex flex-col justify-between space-y-3"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Claim #{idx + 1}
                      </span>
                      <span
                        className={`text-[10px] font-semibold px-2 py-0.5 rounded capitalize ${
                          claim.status === "verified"
                            ? "bg-emerald-100 text-emerald-800"
                            : claim.status === "waived"
                            ? "bg-slate-100 text-slate-700"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {claim.status || "unsourced"}
                      </span>
                    </div>
                    <p className="text-sm font-medium text-slate-800">
                      &ldquo;{claim.text || claim.claim}&rdquo;
                    </p>
                    {(claim.verified_by || claim.verification_note) && (
                      <div className="mt-2 rounded-lg bg-slate-50 border border-slate-200/80 px-2.5 py-2 text-[11px] text-slate-600 space-y-0.5">
                        <div>
                          <span className="font-semibold text-slate-800">
                            {claim.status === "waived" ? "Waived by" : "Verified by"}:
                          </span>{" "}
                          {claim.verified_by || "Operator"}
                          {claim.verified_at ? ` · ${new Date(claim.verified_at).toLocaleString()}` : ""}
                        </div>
                        {claim.source_used && (
                          <div className="text-slate-600">
                            <span className="font-semibold text-slate-700">Source used:</span> {claim.source_used}
                          </div>
                        )}
                        {claim.verification_note && (
                          <div className="text-slate-600">
                            <span className="font-semibold text-slate-700">Note:</span> {claim.verification_note}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-2 text-xs text-slate-500">
                    <span className="truncate max-w-[200px] inline-flex items-center gap-1">
                      <span>Source:</span>
                      {String(claim.source || "").startsWith("http") ? (
                        <a
                          href={String(claim.source)}
                          target="_blank"
                          rel="noreferrer"
                          className="font-semibold text-sky-700 hover:underline inline-flex items-center gap-0.5 truncate"
                        >
                          <span className="truncate">{claim.source}</span>
                          <ExternalLink className="w-3 h-3 shrink-0" />
                        </a>
                      ) : (
                        <strong>{claim.source || "Client proof points"}</strong>
                      )}
                    </span>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          const src = String(claim.source_used || claim.source || "Client proof points");
                          setClaimModal({
                            index: idx,
                            decision: "verify",
                            claimText: String(claim.text || claim.claim || ""),
                            sourceText: src,
                          });
                          setClaimSourceUsed(src);
                          setClaimNote(String(claim.verification_note || `Verified against ${src}`));
                        }}
                        className="text-xs text-emerald-700 font-semibold hover:underline flex items-center gap-1"
                      >
                        <Check className="w-3 h-3" /> {claim.status === "verified" ? "Re-verify" : "Verify Claim"}
                      </button>
                      {claim.status !== "verified" && (
                        <button
                          type="button"
                          onClick={() => {
                            const src = String(claim.source_used || claim.source || "Client proof points");
                            setClaimModal({
                              index: idx,
                              decision: "waive",
                              claimText: String(claim.text || claim.claim || ""),
                              sourceText: src,
                            });
                            setClaimSourceUsed(src);
                            setClaimNote(String(claim.verification_note || ""));
                          }}
                          className="text-xs text-slate-600 font-medium hover:underline"
                        >
                          Waive (reason)
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* TAB 3: VERSION DIFF */}
      {activeTab === "diff" && (
        <div className="space-y-4">
          <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <span className="text-xs font-semibold text-slate-700">Compare Versions:</span>
              <div className="flex items-center gap-2 text-xs">
                <span>Base (v1):</span>
                <select
                  value={diffV1}
                  onChange={(e) => setDiffV1(Number(e.target.value))}
                  className="px-2.5 py-1 border border-slate-300 rounded-lg bg-white"
                >
                  {item?.versions?.map((v) => (
                    <option key={v.version_no} value={v.version_no}>
                      v{v.version_no} - {v.title.slice(0, 30)}
                    </option>
                  ))}
                </select>

                <span>Target (v2):</span>
                <select
                  value={diffV2}
                  onChange={(e) => setDiffV2(Number(e.target.value))}
                  className="px-2.5 py-1 border border-slate-300 rounded-lg bg-white"
                >
                  {item?.versions?.map((v) => (
                    <option key={v.version_no} value={v.version_no}>
                      v{v.version_no} - {v.title.slice(0, 30)}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <button
              onClick={handleLoadDiff}
              disabled={diffLoading}
              className="inline-flex items-center px-3.5 py-1.5 bg-slate-900 text-white rounded-lg text-xs font-medium hover:bg-slate-800 shadow-sm transition disabled:opacity-50"
            >
              {diffLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin mr-1.5" /> : <GitCompare className="w-3.5 h-3.5 mr-1.5" />}
              Generate Diff
            </button>
          </div>

          {diffData && (
            <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-2xs">
              <div className="px-4 py-2.5 bg-slate-100/70 border-b border-slate-200 flex items-center justify-between text-xs text-slate-600">
                <span>
                  Diff between <strong>v{diffData.v1}</strong> and <strong>v{diffData.v2}</strong>
                </span>
                <span>
                  Word count change:{" "}
                  <strong
                    className={
                      diffData.word_count_change >= 0 ? "text-emerald-700" : "text-rose-700"
                    }
                  >
                    {diffData.word_count_change >= 0 ? `+${diffData.word_count_change}` : diffData.word_count_change}
                  </strong>
                </span>
              </div>

              <div className="p-4 font-mono text-xs overflow-x-auto max-h-[500px] space-y-0.5 bg-slate-950 text-slate-100">
                {diffData.diff.length === 0 ? (
                  <div className="text-slate-400 py-4 text-center font-sans">
                    No textual differences between selected versions.
                  </div>
                ) : (
                  diffData.diff.map((line, idx) => {
                    const isAdd = line.startsWith("+") && !line.startsWith("+++");
                    const isRem = line.startsWith("-") && !line.startsWith("---");
                    const isHdr = line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++");

                    return (
                      <div
                        key={idx}
                        className={`px-2 py-0.5 rounded-xs ${
                          isAdd
                            ? "bg-emerald-950/80 text-emerald-300 font-semibold"
                            : isRem
                            ? "bg-rose-950/80 text-rose-300 line-through font-semibold"
                            : isHdr
                            ? "text-blue-400 font-bold"
                            : "text-slate-400"
                        }`}
                      >
                        {line}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: GROUNDING BRIEF */}
      {activeTab === "brief" && (
        <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-2xs space-y-6">
          <div>
            <h3 className="text-lg font-bold text-slate-900">
              {item?.brief?.title || "Associated Brief"}
            </h3>
            {item?.brief?.angle && (
              <p className="text-sm text-slate-600 mt-1 italic">
                &ldquo;{item.brief.angle}&rdquo;
              </p>
            )}
          </div>

          {/* Outline section */}
          <div>
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-3">
              Strategic Outline
            </h4>
            <div className="space-y-3">
              {item?.brief?.outline?.map((section: { heading?: string; points?: string[] }, idx: number) => (
                <div key={idx} className="p-3 bg-slate-50 border border-slate-200 rounded-xl">
                  <h5 className="font-semibold text-slate-800 text-sm mb-1.5">
                    {section.heading || `Section ${idx + 1}`}
                  </h5>
                  <ul className="list-disc pl-5 text-xs text-slate-600 space-y-1">
                    {section.points?.map((pt: string, j: number) => (
                      <li key={j}>{pt}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>

          {/* Target Prompts */}
          <div>
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
              Target Prompts & Queries
            </h4>
            <div className="flex flex-wrap gap-2">
              {item?.prompts?.map((p) => (
                <span
                  key={p.id}
                  className="px-3 py-1 bg-blue-50 text-blue-800 border border-blue-200 rounded-lg text-xs font-medium"
                >
                  {p.text}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 5: PUBLICATIONS */}
      {activeTab === "publications" && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900 mb-1">Publications & Verification History</h3>
            <p className="text-xs text-slate-500 mb-4">
              Real-time audit records of CMS syncs, HTTP 200 health checks, canonical URL validation, and Schema.org JSON-LD structured data.
            </p>

            {publications.length === 0 ? (
              <div className="text-center py-10 bg-slate-50 rounded-xl border border-dashed border-slate-200">
                <Globe className="w-8 h-8 text-slate-400 mx-auto mb-2" />
                <h4 className="text-xs font-semibold text-slate-700">No Publications Recorded</h4>
                <p className="text-xs text-slate-500 mt-1">
                  Once this draft version is approved, click &quot;Publish Content&quot; to deploy to your CMS.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500 font-medium">
                      <th className="pb-2.5">Live Published URL</th>
                      <th className="pb-2.5">Job Status</th>
                      <th className="pb-2.5">HTTP Code</th>
                      <th className="pb-2.5">Canonical Link</th>
                      <th className="pb-2.5">JSON-LD Schema</th>
                      <th className="pb-2.5">Published At</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {publications.map((pub) => (
                      <tr key={pub.id} className="hover:bg-slate-50 transition">
                        <td className="py-3 max-w-xs truncate font-mono">
                          {pub.url ? (
                            <a
                              href={pub.url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-blue-600 hover:underline inline-flex items-center gap-1"
                            >
                              <span className="truncate">{pub.url}</span>
                              <ExternalLink className="w-3 h-3 flex-shrink-0" />
                            </a>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                        <td className="py-3">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                              pub.status === "succeeded"
                                ? "bg-emerald-100 text-emerald-800"
                                : pub.status === "running"
                                ? "bg-blue-100 text-blue-800"
                                : "bg-rose-100 text-rose-800"
                            }`}
                          >
                            {pub.status}
                          </span>
                        </td>
                        <td className="py-3 font-mono text-slate-700">{pub.http_status || "—"}</td>
                        <td className="py-3">
                          {pub.canonical_verified ? (
                            <span className="text-emerald-600 font-medium flex items-center gap-1">
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Verified
                            </span>
                          ) : (
                            <span className="text-slate-400">Pending</span>
                          )}
                        </td>
                        <td className="py-3">
                          {pub.jsonld_verified ? (
                            <span className="text-emerald-600 font-medium flex items-center gap-1">
                              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Article Schema
                            </span>
                          ) : (
                            <span className="text-slate-400">Pending</span>
                          )}
                        </td>
                        <td className="py-3 text-slate-500">
                          {pub.published_at ? new Date(pub.published_at).toLocaleString() : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Approval Decision Modal */}
      {showApprovalModal && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl max-w-md w-full border border-slate-200 shadow-xl overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900">Approval Gate Signoff</h3>
                <p className="text-xs text-slate-500">
                  Enforces strict human verification before content can be published.
                </p>
              </div>
              <button
                onClick={() => setShowApprovalModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-2">
                  Review Decision *
                </label>
                <div className="grid grid-cols-3 gap-2">
                  <button
                    type="button"
                    onClick={() => setApprovalAction("approve")}
                    className={`py-2 px-3 rounded-lg text-xs font-medium border flex items-center justify-center gap-1 transition ${
                      approvalAction === "approve"
                        ? "bg-emerald-600 text-white border-emerald-600"
                        : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <Check className="w-3.5 h-3.5" /> Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => setApprovalAction("request_changes")}
                    className={`py-2 px-3 rounded-lg text-xs font-medium border flex items-center justify-center gap-1 transition ${
                      approvalAction === "request_changes"
                        ? "bg-amber-600 text-white border-amber-600"
                        : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <MessageSquare className="w-3.5 h-3.5" /> Revisions
                  </button>
                  <button
                    type="button"
                    onClick={() => setApprovalAction("reject")}
                    className={`py-2 px-3 rounded-lg text-xs font-medium border flex items-center justify-center gap-1 transition ${
                      approvalAction === "reject"
                        ? "bg-rose-600 text-white border-rose-600"
                        : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <X className="w-3.5 h-3.5" /> Reject
                  </button>
                </div>
              </div>

              {approvalAction === "approve" && unverifiedClaimsCount > 0 && (
                <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs space-y-1">
                  <div className="font-semibold flex items-center gap-1.5">
                    <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0" />
                    Approval blocked: {unverifiedClaimsCount} unverified claim(s)
                  </div>
                  <p>
                    Every factual claim in v{currentVer?.version_no ?? 1} must be verified or waived with a recorded reason before signoff can approve publishing.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setShowApprovalModal(false);
                      setActiveTab("claims");
                    }}
                    className="text-xs font-semibold text-amber-900 underline"
                  >
                    Go to Claims &amp; Grounding tab
                  </button>
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Reviewer Notes / Feedback
                </label>
                <textarea
                  rows={3}
                  value={approvalComment}
                  onChange={(e) => setApprovalComment(e.target.value)}
                  placeholder="e.g. All facts verified against customer benchmark. Ready for client review."
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowApprovalModal(false)}
                  className="px-4 py-2 border border-slate-200 rounded-lg text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <ActionButton
                  label={
                    approvalAction === "approve"
                      ? "Approve Draft for Publishing"
                      : approvalAction === "request_changes"
                      ? "Request Draft Revisions"
                      : "Reject Draft"
                  }
                  kind={approvalAction === "approve" ? "DO" : "MARK"}
                  variant="primary"
                  size="sm"
                  busy={actionLoading === "approval-action"}
                  disabled={approvalAction === "approve" && unverifiedClaimsCount > 0}
                  icon={<Check className="w-3.5 h-3.5" />}
                  whatThisDoes={
                    approvalAction === "approve"
                      ? "Marks this draft approved so it can be published to a target."
                      : "Records reviewer feedback without approving the draft."
                  }
                  onPreview={
                    clientId && item?.current_version?.approval_id
                      ? () =>
                          contentApi.previewActionApproval(
                            clientId,
                            item.current_version!.approval_id!,
                            approvalAction,
                            approvalComment || undefined
                          )
                      : undefined
                  }
                  onRun={handleDecideApproval}
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Claim Verify / Waive Modal */}
      {claimModal && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl max-w-md w-full border border-slate-200 shadow-xl overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  {claimModal.decision === "verify"
                    ? `Verify Claim #${claimModal.index + 1}`
                    : `Waive Claim #${claimModal.index + 1} with Reason`}
                </h3>
                <p className="text-xs text-slate-500">
                  Persists verifier identity, timestamp, and note on this version.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setClaimModal(null)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-6 space-y-4">
              <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl text-xs text-slate-700 space-y-1">
                <div className="font-semibold text-slate-900">&ldquo;{claimModal.claimText}&rdquo;</div>
                <div className="text-slate-500 flex items-center gap-1 flex-wrap">
                  <span>Source:</span>
                  {claimModal.sourceText.startsWith("http") ? (
                    <a
                      href={claimModal.sourceText}
                      target="_blank"
                      rel="noreferrer"
                      className="text-sky-700 underline inline-flex items-center gap-0.5"
                    >
                      {claimModal.sourceText}
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  ) : (
                    <span>{claimModal.sourceText}</span>
                  )}
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Source URL / Proof Point Checked
                </label>
                <input
                  type="text"
                  value={claimSourceUsed}
                  onChange={(e) => setClaimSourceUsed(e.target.value)}
                  placeholder="https://... or proof point name"
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  {claimModal.decision === "verify" ? "Verification Evidence / Note *" : "Reason for Waiver *"}
                </label>
                <textarea
                  rows={3}
                  value={claimNote}
                  onChange={(e) => setClaimNote(e.target.value)}
                  placeholder={
                    claimModal.decision === "verify"
                      ? "e.g. Confirmed in Q3 product benchmark sheet (p. 4)."
                      : "e.g. Subjective editorial framing waived by client legal review."
                  }
                  className="w-full px-3 py-2 border border-slate-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
                />
                <p className="text-[11px] text-slate-400 mt-1">Minimum 5 characters. Recorded in audit trail.</p>
              </div>
              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setClaimModal(null)}
                  className="px-4 py-2 border border-slate-200 rounded-lg text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleSubmitClaimDecision}
                  disabled={actionLoading === "claim-verify" || claimNote.trim().length < 5}
                  className="px-4 py-2 bg-slate-900 text-white rounded-lg text-xs font-semibold hover:bg-slate-800 disabled:opacity-50 flex items-center gap-1.5"
                >
                  {actionLoading === "claim-verify" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Check className="w-3.5 h-3.5" />
                  )}
                  {claimModal.decision === "verify" ? "Persist Claim Verification" : "Persist Claim Waiver"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Publish Modal */}
      {showPublishModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-sm p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200 animate-in zoom-in-95 duration-200">
            <h3 className="text-lg font-semibold text-slate-900">Publish Content Item</h3>
            <p className="text-xs text-slate-500 mt-0.5 mb-4">
              Select an approved destination target. Footnote automatically embeds JSON-LD schema and verifies live URL health.
            </p>

            {/* Approval Gate status indicator */}
            <div
              className={`p-3 rounded-xl border mb-4 text-xs ${
                isApproved
                  ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                  : "bg-amber-50 border-amber-200 text-amber-800"
              }`}
            >
              <div className="font-semibold flex items-center gap-1.5 mb-0.5">
                {isApproved ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                ) : (
                  <AlertCircle className="w-4 h-4 text-amber-600" />
                )}
                {isApproved ? "Approval Gate: Signed Off" : "Approval Gate: Not Approved"}
              </div>
              <p className="opacity-90">
                {isApproved
                  ? "Current draft version has received formal approval. Safe to publish."
                  : "This draft version has not received an approved signoff. Publishing is blocked by hard security gate."}
              </p>
            </div>

            <div className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Destination Target</label>
                {loadingTargets ? (
                  <div className="text-xs text-slate-400 py-2">Loading configured targets…</div>
                ) : publishTargets.length === 0 ? (
                  <div className="text-xs text-amber-700 bg-amber-50 p-2.5 rounded-lg border border-amber-200">
                    No publishing targets configured yet. Please configure WordPress or Feeds in website settings first.
                  </div>
                ) : (
                  <select
                    value={selectedTargetId}
                    onChange={(e) => setSelectedTargetId(e.target.value)}
                    className="w-full text-xs px-3 py-2 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500 bg-white"
                  >
                    {publishTargets.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name || t.kind.toUpperCase()} ({t.kind}) {t.is_default ? "— Default" : ""}
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Publication Status</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setPostStatus("publish")}
                    className={`px-3 py-2 text-xs font-medium rounded-lg border transition ${
                      postStatus === "publish"
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white text-slate-700 border-slate-200"
                    }`}
                  >
                    Publish Live
                  </button>
                  <button
                    type="button"
                    onClick={() => setPostStatus("draft")}
                    className={`px-3 py-2 text-xs font-medium rounded-lg border transition ${
                      postStatus === "draft"
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white text-slate-700 border-slate-200"
                    }`}
                  >
                    Save as CMS Draft
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowPublishModal(false)}
                  className="px-3 py-1.5 text-xs text-slate-600 hover:text-slate-800"
                >
                  Cancel
                </button>
                <ActionButton
                  label="Publish to Target"
                  kind="DO"
                  variant="primary"
                  size="xs"
                  busy={actionLoading === "publish"}
                  disabled={!isApproved || publishTargets.length === 0}
                  icon={<Send className="w-3.5 h-3.5" />}
                  whatThisDoes="Publishes the approved draft to the selected CMS target and checks HTTP status + JSON-LD."
                  onPreview={clientId ? () => publishingApi.previewPublishItem(clientId, itemId, { target_id: selectedTargetId || undefined, post_status: postStatus }) : undefined}
                  onRun={executePublish}
                />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiRequestError, apiClient } from '../api/client'
import { Alert } from '../components/ui/Alert'
import { formatDateTime, formatNumber } from '../lib/format'

function countsLabel(counts: Record<string, number> | null) {
  if (!counts) return null
  return Object.entries(counts).map(([name, count]) => (
    <div key={name} className="flex justify-between gap-4 border-b border-[var(--border-color)] py-1.5 last:border-0">
      <span className="break-all">{name}</span>
      <span className="shrink-0 font-mono tabular-nums">{formatNumber(count)}</span>
    </div>
  ))
}

function statusLabel(status: string | null) {
  switch (status) {
    case 'PENDING_REVIEW': return 'Chờ duyệt'
    case 'APPROVED': return 'Đã duyệt'
    case 'REVOKED': return 'Đã thu hồi'
    case 'APPROVAL_IN_PROGRESS': return 'Đang duyệt dở'
    case 'REVOCATION_IN_PROGRESS': return 'Đang thu hồi dở'
    case 'BUILDING': return 'Đang xử lý'
    case 'READY': return 'Sẵn sàng'
    default: return status ?? 'Chưa có'
  }
}

export function SourceManifestReviewPage() {
  const queryClient = useQueryClient()
  const [reason, setReason] = useState('')
  const [digestConfirmation, setDigestConfirmation] = useState('')
  const current = useQuery({
    queryKey: ['source-manifest-current'],
    queryFn: apiClient.sourceManifestCurrent,
    refetchInterval: 30_000,
  })
  const audit = useQuery({
    queryKey: ['source-manifest-audit'],
    queryFn: () => apiClient.sourceManifestAudit(50),
  })
  const mutation = useMutation({
    mutationFn: ({ runId, action, digest, reviewReason }: {
      runId: string
      action: 'approve' | 'revoke'
      digest: string
      reviewReason: string
    }) => apiClient.reviewSourceManifest(runId, action, {
      expected_source_manifest_sha256: digest,
      reason: reviewReason,
    }),
    onSuccess: async () => {
      setDigestConfirmation('')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['source-manifest-current'] }),
        queryClient.invalidateQueries({ queryKey: ['source-manifest-audit'] }),
      ])
    },
  })

  const candidate = current.data?.candidate ?? null
  const attempt = candidate?.attempt ?? null
  const action = attempt?.action ?? (
    candidate?.status === 'READY' && candidate.approval_status === 'APPROVED' ? 'REVOKE' : 'APPROVE'
  )
  const actionAllowed = attempt
    ? attempt.can_resume && !candidate?.integrity_error
    : action === 'APPROVE'
      ? Boolean(candidate?.reviewable)
      : candidate?.status === 'READY' && candidate.approval_status === 'APPROVED' && !candidate.integrity_error
  const digest = candidate?.source_manifest_sha256 ?? ''
  const reasonReady = reason.trim().length >= 10
  const canSubmit = Boolean(
    candidate?.run_id && digest && digestConfirmation === digest && reasonReady
    && actionAllowed && !mutation.isPending,
  )

  useEffect(() => {
    if (attempt) setReason(attempt.reason)
  }, [attempt?.action, attempt?.reason, attempt?.started_at])

  useEffect(() => {
    document.title = 'Duyệt nguồn Olist | Olist Seller Center'
  }, [])

  const submit = () => {
    if (!candidate?.run_id || !canSubmit) return
    mutation.mutate({
      runId: candidate.run_id,
      action: action === 'APPROVE' ? 'approve' : 'revoke',
      digest,
      reviewReason: reason.trim(),
    })
  }

  const mutationError = mutation.error
  const isConflict = mutationError instanceof ApiRequestError && mutationError.status === 409
  const message = mutationError instanceof Error ? mutationError.message : null

  return (
    <div className="space-y-6">
      <header>
        <h1 className="m-0 text-2xl font-bold">Duyệt snapshot nguồn Olist</h1>
        <p className="mb-0 mt-2 max-w-3xl text-sm text-[var(--text-muted)]">
          Duyệt chỉ kích hoạt snapshot sau khi đối chiếu identity của manifest, file/code hash, registry, stage, counts và SHA-256.
          Thu hồi chặn các request đọc mới khi registry chuyển sang trạng thái đang thu hồi; request đã bắt đầu có thể hoàn tất. Màn hình này không hiển thị dữ liệu đơn hàng.
        </p>
      </header>

      {!current.data?.available && current.data?.message && (
        <Alert tone="info" title="Chưa có nguồn để duyệt" description={current.data.message} />
      )}
      {current.isError && <Alert tone="error" title="Không tải được registry nguồn Olist" description="Kiểm tra quyền duyệt và kết nối dịch vụ nguồn." />}
      {candidate && (
        <section className="surface-card space-y-5 p-5" aria-labelledby="source-candidate-title">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 id="source-candidate-title" className="m-0 text-lg font-semibold">Manifest hiện hành</h2>
              <p className="mb-0 mt-1 break-all font-mono text-xs text-[var(--text-muted)]">Run {candidate.run_id ?? '—'}</p>
            </div>
            <div className="rounded-full border border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 py-1.5 text-sm font-semibold">
              {statusLabel(candidate.status)} · {statusLabel(candidate.approval_status)}
            </div>
          </div>

          <dl className="grid gap-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
            <div><dt className="text-[var(--text-muted)]">Data version</dt><dd className="m-0 font-medium">{candidate.data_version ?? '—'}</dd></div>
            <div><dt className="text-[var(--text-muted)]">Scope / stage</dt><dd className="m-0 font-medium">{candidate.scope ?? '—'} · {candidate.stage_status ?? '—'}</dd></div>
            <div className="sm:col-span-2"><dt className="text-[var(--text-muted)]">SHA-256 source manifest</dt><dd className="m-0 break-all font-mono text-xs">{candidate.source_manifest_sha256 ?? '—'}</dd></div>
          </dl>

          {candidate.integrity_error && <Alert tone="error" title="Manifest chưa đủ điều kiện duyệt" description={candidate.integrity_error} />}
          {attempt && (
            <Alert tone="warning" title="Thao tác trước đang chờ hoàn tất">
              <p className="m-0">{attempt.action === 'APPROVE' ? 'Duyệt nguồn' : 'Thu hồi nguồn'} bắt đầu lúc {formatDateTime(attempt.started_at)}. {attempt.can_resume ? 'Bạn có thể tiếp tục với cùng lý do.' : 'Chỉ người khởi tạo thao tác này mới có thể tiếp tục.'}</p>
            </Alert>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-[var(--border-color)] p-4">
              <h3 className="m-0 text-sm font-semibold">Số lượng raw theo collection</h3>
              <div className="mt-2 text-xs">{countsLabel(candidate.output_collection_counts) ?? <span className="text-[var(--text-muted)]">Chưa có</span>}</div>
            </div>
            {candidate.stage_status === 'REPAIRED' && (
              <div className="rounded-xl border border-[var(--border-color)] p-4">
                <h3 className="m-0 text-sm font-semibold">Số lượng sau repair</h3>
                <p className="mb-0 mt-2 break-all font-mono text-[11px] text-[var(--text-muted)]">Repair run: {candidate.repair_run_id ?? '—'}</p>
                <p className="mb-0 mt-1 break-all font-mono text-[11px] text-[var(--text-muted)]">SHA-256 mã R1: {candidate.repair_code_sha256 ?? '—'}</p>
                <div className="mt-2 text-xs">{countsLabel(candidate.repair_output_collection_counts) ?? <span className="text-[var(--text-muted)]">Chưa có</span>}</div>
              </div>
            )}
          </div>

          {mutation.isSuccess && <Alert tone="info" title={mutation.data?.action === 'APPROVE' ? 'Đã duyệt nguồn' : 'Đã thu hồi nguồn'} description="Registry đã cập nhật. Các route nghiên cứu sẽ dùng trạng thái mới ở lần request kế tiếp." />}
          {message && <Alert tone="error" title={isConflict ? 'Nguồn đã thay đổi' : 'Không hoàn tất được thao tác'} description={isConflict ? 'Tải lại manifest để kiểm tra trạng thái và SHA-256 hiện hành rồi thử lại.' : message} />}

          <form className="space-y-3 border-t border-[var(--border-color)] pt-4" onSubmit={(event) => { event.preventDefault(); submit() }}>
            {actionAllowed ? (
              <>
                <label className="grid gap-1 text-sm font-medium">
                  {action === 'APPROVE' ? 'Lý do duyệt' : 'Lý do thu hồi'}
                  <textarea
                    className="min-h-24 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] p-3 text-sm"
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    minLength={10}
                    maxLength={500}
                    required
                    placeholder="Nêu căn cứ review; không nhập dữ liệu cá nhân."
                    disabled={Boolean(attempt)}
                  />
                </label>
                <label className="grid gap-1 text-sm font-medium">
                  Nhập lại SHA-256 để xác nhận
                  <input
                    className="min-h-11 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 font-mono text-xs"
                    value={digestConfirmation}
                    onChange={(event) => setDigestConfirmation(event.target.value.trim())}
                    autoComplete="off"
                    spellCheck={false}
                    required
                  />
                </label>
                <button type="submit" className="sh-btn sh-btn-primary" disabled={!canSubmit}>
                  {mutation.isPending ? 'Đang ghi trạng thái…' : attempt ? 'Tiếp tục thao tác' : action === 'APPROVE' ? 'Duyệt manifest' : 'Thu hồi phê duyệt'}
                </button>
              </>
            ) : (
              <p className="m-0 text-sm text-[var(--text-muted)]">
                {attempt ? 'Thao tác đang khóa nguồn; hãy dùng cùng tài khoản khởi tạo để tiếp tục.' : 'Không có thao tác cần thực hiện với trạng thái hiện tại.'}
              </p>
            )}
          </form>
        </section>
      )}

      <section className="surface-card space-y-3 p-5" aria-labelledby="source-audit-title">
        <div className="flex items-baseline justify-between gap-3">
          <div>
            <h2 id="source-audit-title" className="m-0 text-lg font-semibold">Audit duyệt nguồn gần đây</h2>
            <p className="mb-0 mt-1 text-xs text-[var(--text-muted)]">Append-only; actor, lý do, digest và correlation ID được lưu cho mỗi quyết định.</p>
          </div>
          <button type="button" className="sh-btn sh-btn-outline" onClick={() => void audit.refetch()}>Tải lại</button>
        </div>
        {audit.isError && <Alert tone="error" title="Không tải được audit" description="Cần permission audit.read và dịch vụ review hoạt động." />}
        {!audit.isLoading && (audit.data?.items.length ?? 0) === 0 && <p className="m-0 text-sm text-[var(--text-muted)]">Chưa có sự kiện duyệt hoặc thu hồi.</p>}
        {(audit.data?.items ?? []).map((item) => (
          <article key={`${item.correlation_id}-${item.occurred_at}`} className="grid gap-1 border-t border-[var(--border-color)] pt-3 text-xs sm:grid-cols-2">
            <p className="m-0 font-semibold">{item.action === 'APPROVE' ? 'Duyệt nguồn' : 'Thu hồi nguồn'} · quyết định {item.target_approval_status}</p>
            <p className="m-0 text-[var(--text-muted)] sm:text-right">{formatDateTime(item.occurred_at)} · {item.actor_id} ({item.actor_roles.join(', ')})</p>
            <p className="m-0 break-all font-mono text-[var(--text-muted)]">{item.run_id} · {item.source_manifest_sha256}{item.repair_run_id ? ` · repair ${item.repair_run_id}` : ''}</p>
            {item.repair_code_sha256 && <p className="m-0 break-all font-mono text-[var(--text-muted)] sm:col-span-2">SHA-256 mã R1: {item.repair_code_sha256}</p>}
            <p className="m-0 sm:text-right">Lý do: {item.reason}</p>
            <p className="m-0 break-all text-[var(--text-muted)] sm:col-span-2">Correlation ID: {item.correlation_id}</p>
          </article>
        ))}
      </section>
    </div>
  )
}

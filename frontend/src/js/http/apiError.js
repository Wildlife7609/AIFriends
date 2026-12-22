const DEFAULT_FALLBACK_MSG = 'Something went wrong. Please try again.'

/**
 * Normalize an Axios/HTTP error into a consistent UI-friendly shape.
 * Does not trigger toasts or token refreshes; callers decide how to display it.
 */
export function parseApiError(err, fallback = DEFAULT_FALLBACK_MSG) {
    const response = err?.response
    const data = response?.data && typeof response.data === 'object' ? response.data : null
    const status = typeof response?.status === 'number' ? response.status : null

    const msg =
        (typeof data?.msg === 'string' && data.msg.trim())
        || (typeof data?.detail === 'string' && data.detail.trim())
        || fallback

    const code =
        (typeof data?.code === 'string' && data.code.trim())
        || (status ? `http_${status}` : 'network_error')

    const wait = typeof data?.wait === 'number' ? data.wait : null
    const details = data?.details ?? null

    return { code, msg, status, wait, details }
}

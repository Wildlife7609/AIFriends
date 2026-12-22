const DEFAULT_FALLBACK_MSG = 'Something went wrong. Please try again.'

/**
 * Extract a user-facing message from an Axios/HTTP error without leaking raw Axios errors.
 */
export function getApiErrorMessage(err, fallback = DEFAULT_FALLBACK_MSG) {
    const data = err?.response?.data
    if (data && typeof data === 'object') {
        if (typeof data.msg === 'string' && data.msg.trim()) return data.msg.trim()
        if (typeof data.detail === 'string' && data.detail.trim()) return data.detail.trim()
    }
    return fallback
}

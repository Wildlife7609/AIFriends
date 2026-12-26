/**
 * Shared response shape guard for domain API modules.
 * Guards against non-JSON proxy fallbacks (e.g. an HTML 200 page) slipping through as success.
 */
export function assertOk(data, fallbackMsg) {
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
        const err = new Error(fallbackMsg)
        err.isApiError = true
        throw err
    }
    return data
}

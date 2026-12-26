/**
 * Shared response contract check for domain API modules.
 * Every successful JSON API endpoint returns `{ result: true, ... }`.
 */
export function assertOk(data, fallbackMsg) {
    if (!data || typeof data !== 'object' || data.result !== true) {
        const err = new Error(data?.msg || fallbackMsg)
        err.isApiError = true
        throw err
    }
    return data
}

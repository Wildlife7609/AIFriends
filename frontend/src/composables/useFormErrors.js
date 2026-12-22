import { nextTick, ref } from 'vue'

function firstMessage(value) {
    if (typeof value === 'string' && value.trim()) return value.trim()
    if (Array.isArray(value)) {
        for (const item of value) {
            const msg = firstMessage(item)
            if (msg) return msg
        }
    }
    if (value && typeof value === 'object') {
        for (const item of Object.values(value)) {
            const msg = firstMessage(item)
            if (msg) return msg
        }
    }
    return ''
}

export function useFormErrors() {
    const fieldErrors = ref({})
    const formError = ref('')

    function clear() {
        fieldErrors.value = {}
        formError.value = ''
    }

    function clearField(field) {
        if (field in fieldErrors.value) {
            const next = { ...fieldErrors.value }
            delete next[field]
            fieldErrors.value = next
        }
        if (formError.value) formError.value = ''
    }

    function setField(field, msg) {
        fieldErrors.value = { ...fieldErrors.value, [field]: msg }
    }

    function applyApiError(err, knownFields = null) {
        const details = err?.details
        if (details && typeof details === 'object' && !Array.isArray(details)) {
            const allowed = knownFields ? new Set(knownFields) : null
            const mapped = {}
            for (const [key, val] of Object.entries(details)) {
                if (allowed && !allowed.has(key)) continue
                const msg = firstMessage(val)
                if (msg) mapped[key] = msg
            }
            if (Object.keys(mapped).length > 0) {
                fieldErrors.value = { ...fieldErrors.value, ...mapped }
                return true
            }
        }
        formError.value = err?.message || 'Something went wrong. Please try again.'
        return false
    }

    async function scrollToFirstError(rootEl = null) {
        await nextTick()
        const scope = rootEl || document
        const target = scope.querySelector?.('[data-error-field="true"]')
        target?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })
    }

    return {
        fieldErrors,
        formError,
        clear,
        clearField,
        setField,
        applyApiError,
        scrollToFirstError,
    }
}

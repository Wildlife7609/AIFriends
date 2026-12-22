import { describe, it, expect } from 'vitest'
import { parseApiError } from '@/js/http/apiError.js'

describe('parseApiError', () => {
    it('extracts normalized backend error fields', () => {
        const err = {
            response: {
                status: 409,
                data: {
                    result: false,
                    code: 'last_auth_method',
                    msg: 'Set a password before disconnecting Google.',
                },
            },
        }
        expect(parseApiError(err)).toEqual({
            code: 'last_auth_method',
            msg: 'Set a password before disconnecting Google.',
            status: 409,
            wait: null,
            details: null,
        })
    })

    it('extracts wait for throttled 429 responses', () => {
        const err = {
            response: {
                status: 429,
                data: {
                    result: false,
                    code: 'throttled',
                    msg: 'Too many attempts. Please wait 30 seconds and try again.',
                    wait: 30,
                },
            },
        }
        expect(parseApiError(err)).toEqual({
            code: 'throttled',
            msg: 'Too many attempts. Please wait 30 seconds and try again.',
            status: 429,
            wait: 30,
            details: null,
        })
    })

    it('extracts details for validation errors', () => {
        const details = { password: ['Must be at least 8 characters.'] }
        const err = {
            response: {
                status: 400,
                data: {
                    result: false,
                    code: 'validation_error',
                    msg: 'Must be at least 8 characters.',
                    details,
                },
            },
        }
        expect(parseApiError(err)).toEqual({
            code: 'validation_error',
            msg: 'Must be at least 8 characters.',
            status: 400,
            wait: null,
            details,
        })
    })

    it('falls back to DRF detail or fallback message', () => {
        const drfErr = {
            response: {
                status: 403,
                data: { detail: 'Forbidden action.' },
            },
        }
        expect(parseApiError(drfErr, 'Custom fallback')).toEqual({
            code: 'http_403',
            msg: 'Forbidden action.',
            status: 403,
            wait: null,
            details: null,
        })

        expect(parseApiError(new Error('Network Error'), 'Connection lost.')).toEqual({
            code: 'network_error',
            msg: 'Connection lost.',
            status: null,
            wait: null,
            details: null,
        })
    })

    it('handles non-object proxy responses, blank fields, and nullish input', () => {
        const proxyHtmlErr = {
            response: {
                status: 502,
                data: '<html><body>502 Bad Gateway</body></html>',
            },
        }
        expect(parseApiError(proxyHtmlErr, 'Service temporarily unavailable.')).toEqual({
            code: 'http_502',
            msg: 'Service temporarily unavailable.',
            status: 502,
            wait: null,
            details: null,
        })

        const blankFieldsErr = {
            response: {
                status: 400,
                data: { code: '   ', msg: '   ' },
            },
        }
        expect(parseApiError(blankFieldsErr, 'Fallback message')).toEqual({
            code: 'http_400',
            msg: 'Fallback message',
            status: 400,
            wait: null,
            details: null,
        })

        expect(parseApiError(null, 'Fallback message')).toEqual({
            code: 'network_error',
            msg: 'Fallback message',
            status: null,
            wait: null,
            details: null,
        })
    })
})

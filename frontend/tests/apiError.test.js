import { describe, it, expect } from 'vitest'
import { getApiErrorMessage } from '@/js/http/apiError.js'

describe('getApiErrorMessage', () => {
    it('returns backend msg when present', () => {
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
        expect(getApiErrorMessage(err)).toBe('Set a password before disconnecting Google.')
    })

    it('falls back to DRF detail when msg is absent', () => {
        const drfErr = {
            response: {
                status: 403,
                data: { detail: 'Forbidden action.' },
            },
        }
        expect(getApiErrorMessage(drfErr, 'Custom fallback')).toBe('Forbidden action.')
    })

    it('uses fallback for network errors, proxy HTML responses, blank fields, and nullish input', () => {
        expect(getApiErrorMessage(new Error('Network Error'), 'Connection lost.')).toBe('Connection lost.')

        const proxyHtmlErr = {
            response: {
                status: 502,
                data: '<html><body>502 Bad Gateway</body></html>',
            },
        }
        expect(getApiErrorMessage(proxyHtmlErr, 'Service temporarily unavailable.')).toBe('Service temporarily unavailable.')

        const blankFieldsErr = {
            response: {
                status: 400,
                data: { msg: '   ', detail: '' },
            },
        }
        expect(getApiErrorMessage(blankFieldsErr, 'Fallback message')).toBe('Fallback message')
        expect(getApiErrorMessage(null)).toBe('Something went wrong. Please try again.')
    })
})

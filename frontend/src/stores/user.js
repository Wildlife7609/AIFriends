import { defineStore } from "pinia"
import { computed, ref } from "vue"
import { useBackgroundStore } from "@/stores/background"
import { useGeminiKeyStore } from "@/stores/geminiKey"

function defaultAuthMethods() {
    return {
        password: true,
        google: {
            enabled: false,
            connected: false,
            email: null,
        },
    }
}

export const useUserStore = defineStore('user', () => {
    const id = ref()
    const username = ref('')
    const photo = ref('')
    const profile = ref('')
    const accessToken = ref('')
    const hasPulledUserInfo = ref(false)
    const authMethods = ref(defaultAuthMethods())
    const reauthSetPasswordValid = ref(false)
    const hasUsablePassword = computed(() => authMethods.value.password)

    function isLogin() {
        return !!accessToken.value // 必须带value
    }

    function setAccessToken(token) {
        accessToken.value = token
    }

    function setProfile(data) {
        username.value = data.username
        photo.value = data.photo
        profile.value = data.profile
    }

    function setAuthMethods(methods) {
        if (!methods || typeof methods !== 'object') return
        const google = methods.google || {}
        authMethods.value = {
            password: typeof methods.password === 'boolean' ? methods.password : authMethods.value.password,
            google: {
                enabled: Boolean(google.enabled),
                connected: Boolean(google.connected),
                email: typeof google.email === 'string' && google.email ? google.email : null,
            },
        }
    }

    function setReauthSetPasswordValid(value) {
        reauthSetPasswordValid.value = Boolean(value)
    }

    function setUserInfo(data) {
        id.value = data.user_id
        setProfile(data)
        if (data.auth_methods && typeof data.auth_methods === 'object') {
            setAuthMethods(data.auth_methods)
        } else if (typeof data.has_usable_password === 'boolean') {
            authMethods.value = {
                ...authMethods.value,
                password: data.has_usable_password,
            }
        }
        if (typeof data.reauth_set_password_valid === 'boolean') {
            reauthSetPasswordValid.value = data.reauth_set_password_valid
        }
    }

    function logout() {
        id.value = 0
        username.value = ''
        photo.value = ''
        profile.value = ''
        accessToken.value = ''
        authMethods.value = defaultAuthMethods()
        reauthSetPasswordValid.value = false
        useBackgroundStore().forgetAccountImage()
        useGeminiKeyStore().reset()
    }

    function setHasPulledUserInfo(value) {
        hasPulledUserInfo.value = value
    }

    return {
        id,
        username,
        photo,
        profile,
        accessToken, // 必须返回，否则无法在组件中获取accessToken的值
        setAccessToken,
        isLogin,
        setProfile,
        setAuthMethods,
        setReauthSetPasswordValid,
        setUserInfo,
        logout,
        hasPulledUserInfo,
        hasUsablePassword,
        authMethods,
        reauthSetPasswordValid,
        setHasPulledUserInfo,
    }
})

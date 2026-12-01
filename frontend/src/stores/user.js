import { defineStore } from "pinia"
import { ref } from "vue"

export const useUserStore = defineStore('user', () => {
    const id = ref()
    const username = ref('')
    const photo = ref('')
    const profile = ref('')
    const accessToken = ref('')
    const hasPulledUserInfo = ref(false)
    const hasUsablePassword = ref(true)

    function isLogin() {
        return !!accessToken.value // 必须带value
    }

    function setAccessToken(token) {
        accessToken.value = token
    }

    function setUserInfo(data) {
        id.value = data.user_id
        username.value = data.username
        photo.value = data.photo
        profile.value = data.profile
        if (typeof data.has_usable_password === 'boolean') hasUsablePassword.value = data.has_usable_password
    }

    function logout() {
        id.value = 0
        username.value = ''
        photo.value = ''
        profile.value = ''
        accessToken.value = ''
        hasUsablePassword.value = true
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
        setUserInfo,
        logout,
        hasPulledUserInfo,
        hasUsablePassword,
        setHasPulledUserInfo,
    }
})

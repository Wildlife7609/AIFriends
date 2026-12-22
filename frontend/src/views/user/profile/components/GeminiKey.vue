<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import api from '@/js/http/api'
import { useGeminiKeyStore } from '@/stores/geminiKey'
import { useConfirmStore } from '@/stores/confirm'

const emit = defineEmits(['toast'])
const geminiKey = useGeminiKeyStore()
const confirmDialog = useConfirmStore()

const newKey = ref('')
const keyError = ref('')
const isSaving = ref(false)
const isRemoving = ref(false)

watch(newKey, () => {
    if (keyError.value) keyError.value = ''
})

const updatedAt = computed(() =>
    geminiKey.updateTime ? new Date(geminiKey.updateTime).toLocaleString() : ''
)

onMounted(async () => {
    try {
        const res = await api.get('/api/user/gemini_key/')
        if (res.data.result) geminiKey.setStatus(res.data.data)
    } catch {
        // 状态查询失败时保持现状
    }
})

async function saveKey() {
    keyError.value = ''
    if (!newKey.value.trim()) {
        keyError.value = 'Please paste your Gemini API key.'
        return
    }
    let res
    isSaving.value = true
    try {
        res = await api.post(
            '/api/user/gemini_key/',
            { api_key: newKey.value.trim() },
            { suppressGlobalBanner: true },
        )
    } catch (err) {
        keyError.value = err.message
        return
    } finally {
        isSaving.value = false
    }

    if (res.data.result) {
        geminiKey.setStatus(res.data.data)
        newKey.value = ''
        emit('toast', 'Key verified and saved!', true)
    } else {
        keyError.value = res.data.msg || 'Failed to save the key.'
    }
}

async function removeKey() {
    const ok = await confirmDialog.ask({
        title: 'Remove your Gemini API key?',
        message: 'AI features will stop working until you add a key again. The key itself stays active in Google AI Studio — delete it there if you no longer need it.',
        confirmText: 'Remove key',
    })
    if (!ok) return
    let res
    isRemoving.value = true
    try {
        res = await api.delete('/api/user/gemini_key/')
    } catch (err) {
        emit('toast', err.message, false)
        return
    } finally {
        isRemoving.value = false
    }

    if (res.data.result) {
        geminiKey.setStatus(res.data.data)
        emit('toast', 'Key removed from AIFriends', true)
    }
}
</script>

<template>
    <div class="flex flex-col gap-6">
        <!-- Current status -->
        <div class="flex flex-wrap items-center gap-3">
            <span v-if="geminiKey.hasKey" class="badge badge-success gap-1 py-3">Active</span>
            <span v-else class="badge badge-warning gap-1 py-3">Not set</span>
            <span v-if="geminiKey.hasKey" class="font-mono text-sm text-base-content/70">
                ••••••••{{ geminiKey.keyHint }}
                <span class="font-sans text-base-content/50 ml-2">updated {{ updatedAt }}</span>
            </span>
            <span v-else class="text-sm text-base-content/70">
                Add a key to chat with characters and use voice and image features.
            </span>
        </div>

        <!-- Save / replace -->
        <form class="flex flex-col gap-2" @submit.prevent="saveKey">
            <div class="flex flex-col sm:flex-row gap-3">
                <input v-model="newKey" type="password" autocomplete="off" spellcheck="false"
                    :aria-invalid="!!keyError"
                    :placeholder="geminiKey.hasKey ? 'Paste a new key to replace the current one' : 'Paste your Gemini API key'"
                    class="input input-bordered w-full font-mono"
                    :class="keyError ? 'input-error' : 'input-primary'" />
                <button type="submit" :disabled="isSaving" class="btn btn-primary px-6 shrink-0">
                    <span v-if="isSaving" class="loading loading-spinner loading-xs"></span>
                    Verify &amp; Save
                </button>
                <button v-if="geminiKey.hasKey" type="button" :disabled="isRemoving" @click="removeKey"
                    class="btn btn-outline btn-error shrink-0">
                    <span v-if="isRemoving" class="loading loading-spinner loading-xs"></span>
                    Remove
                </button>
            </div>
            <p v-if="keyError" role="alert" class="text-xs text-error">{{ keyError }}</p>
        </form>

        <!-- Guide -->
        <div class="flex flex-col gap-3 text-sm">
            <details class="collapse collapse-arrow bg-base-200/50 border border-base-200" open>
                <summary class="collapse-title font-semibold">How to get a key</summary>
                <div class="collapse-content text-base-content/80">
                    <ol class="list-decimal pl-5 space-y-1">
                        <li>Open <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener noreferrer"
                                class="link link-primary">Google AI Studio → API keys</a> and sign in with your Google
                            account.</li>
                        <li>Click <b>Create API key</b>. We recommend creating a <b>new key just for AIFriends</b>,
                            so you can revoke it without affecting anything else.</li>
                        <li>Copy the key, paste it above, and click <b>Verify &amp; Save</b>.</li>
                    </ol>
                </div>
            </details>

            <details class="collapse collapse-arrow bg-base-200/50 border border-base-200">
                <summary class="collapse-title font-semibold">Stay in control of usage and cost</summary>
                <div class="collapse-content text-base-content/80">
                    <ul class="list-disc pl-5 space-y-1">
                        <li><b>Free tier:</b> without billing enabled, Google limits how many requests you can make and
                            does not charge you. Chatting, voice replies, voice input and character lore all work.</li>
                        <li><b>Photos and web search need billing:</b> Google's free tier doesn't include image
                            generation or Google Search. Without billing, Photo won't work and Web search turns
                            itself off. With billing, Google charges each web search separately, so only turn on
                            Web search in chats where you need real-world information.</li>
                        <li><b>Paid tier:</b> if you enable billing on the key's Google Cloud project, set a
                            <b>budget alert</b> in Google Cloud Console → Billing → Budgets &amp; alerts.
                        </li>
                        <li><b>Restrict the key:</b> in Google Cloud Console → APIs &amp; Services → Credentials,
                            limit it to the <b>Generative Language API</b> only.</li>
                        <li><b>Check usage</b> any time in Google AI Studio.</li>
                    </ul>
                </div>
            </details>

            <details class="collapse collapse-arrow bg-base-200/50 border border-base-200">
                <summary class="collapse-title font-semibold">Stop or remove your key at any time</summary>
                <div class="collapse-content text-base-content/80">
                    <ul class="list-disc pl-5 space-y-1">
                        <li><b>Remove</b> above deletes the key from AIFriends immediately.</li>
                        <li><b>Revoke</b> it in Google AI Studio to make it stop working everywhere, instantly.</li>
                        <li>Revoking is the safest option if you ever think your key was exposed.</li>
                    </ul>
                </div>
            </details>

            <details class="collapse collapse-arrow bg-base-200/50 border border-base-200">
                <summary class="collapse-title font-semibold">How AIFriends uses your key</summary>
                <div class="collapse-content text-base-content/80">
                    <ul class="list-disc pl-5 space-y-1">
                        <li>Only for <b>your own</b> requests: chatting, voice replies, voice input, photos and
                            character previews, and indexing background lore for characters you create.</li>
                        <li>Other people chatting with your characters use their own keys, never yours.</li>
                        <li>Your key is stored <b>encrypted</b> and is never shown again; we only display its last 4
                            characters.</li>
                        <li>On Google's free tier, Google may use your chats to improve its products, and human
                            reviewers may read them. Use a key with billing enabled for private conversations. See the
                            <a href="https://ai.google.dev/gemini-api/terms" target="_blank" rel="noopener noreferrer"
                                class="link link-primary">Gemini API terms</a>.
                        </li>
                    </ul>
                </div>
            </details>
        </div>
    </div>
</template>

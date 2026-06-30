<script setup>
import { ref, computed, watch } from 'vue'

const modelValue = defineModel({ type: String, default: '' })

const props = defineProps({
    status: {
        type: String,
        default: 'pending' // 'pending', 'indexing', 'success', 'failed'
    },
    error: {
        type: String,
        default: ''
    }
})

const emit = defineEmits(['retry'])

const fileInput = ref(null)
const isDragging = ref(false)
const isReadingFile = ref(false)
const currentFile = ref(null)
const uploadedFileName = ref('')
const localError = ref('')
const localSuccess = ref('')
const encoding = ref('utf-8')
const encodings = ['utf-8', 'gbk', 'big5', 'shift-jis']

// Re-read and re-decode the file automatically when the user changes the encoding
watch(encoding, () => {
    if (currentFile.value) {
        processFile(currentFile.value)
    }
})

const charCount = computed(() => modelValue.value ? modelValue.value.length : 0)

// Avoid UI lockup on large texts (>= 50k chars) by showing a truncated preview
const isLargeText = computed(() => {
    return !!(modelValue.value && modelValue.value.length > 50000)
})

const displayedText = computed({
    get() {
        if (!modelValue.value) return ''
        if (isLargeText.value) {
            return modelValue.value.substring(0, 5000) + '\n\n... [Lore text is too long and has been truncated in the preview. The complete content will be saved and indexed on the server.]'
        }
        return modelValue.value
    },
    set(val) {
        if (!isLargeText.value) {
            modelValue.value = val || ''
        }
    }
})

const triggerFileSelect = () => {
    fileInput.value?.click()
}

const handleFileChange = (e) => {
    const file = e.target.files?.[0]
    if (file) {
        processFile(file)
    }
}

const handleDrop = (e) => {
    isDragging.value = false
    const file = e.dataTransfer?.files?.[0]
    if (file) {
        processFile(file)
    }
}

const processFile = (file) => {
    localError.value = ''
    localSuccess.value = ''
    uploadedFileName.value = ''
    if (!file.name.endsWith('.txt')) {
        localError.value = 'Only .txt files are supported for Lore upload.'
        setTimeout(() => {
            localError.value = ''
        }, 5000)
        return
    }

    currentFile.value = file // Store reference to current file
    isReadingFile.value = true

    const reader = new FileReader()
    reader.onload = (e) => {
        try {
            const buffer = e.target?.result
            if (buffer instanceof ArrayBuffer) {
                const decoder = new TextDecoder(encoding.value)
                modelValue.value = decoder.decode(buffer)
                uploadedFileName.value = file.name
                localSuccess.value = `Successfully imported "${file.name}"!`
                setTimeout(() => {
                    localSuccess.value = ''
                }, 15000)
            }
        } catch (err) {
            localError.value = 'Error decoding file: ' + err.message
        } finally {
            isReadingFile.value = false
        }
    }
    reader.onerror = () => {
        localError.value = 'Failed to read file.'
        isReadingFile.value = false
    }
    reader.readAsArrayBuffer(file)
}

const clearLore = () => {
    modelValue.value = ''
    uploadedFileName.value = ''
    currentFile.value = null
    if (fileInput.value) {
        fileInput.value.value = ''
    }
}

const downloadLore = () => {
    if (!modelValue.value) return
    const blob = new Blob([modelValue.value], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = (uploadedFileName.value || 'character_lore') + '.txt'
    link.click()
    URL.revokeObjectURL(url)
}

const showTipsModal = ref(false)
</script>

<template>
    <div class="form-control w-full flex flex-col gap-4">
        <div class="flex items-center justify-between border-b border-base-200 pb-2 mb-1">
            <h3 class="text-lg font-bold flex items-center gap-2">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20"
                    fill="currentColor">
                    <path
                        d="M9 4.804A7.968 7.968 0 005.5 4c-1.255 0-2.443.29-3 .804v10A8 8 0 015.5 14c1.255 0 2.443.29 3 .804v-10zM11 4.804A7.968 7.968 0 0114.5 4c-1.255 0-2.443.29-3 .804v10a8 8 0 00-3.5-1c-1.255 0-2.443.29-3 .804v-10z" />
                </svg>
                Character Lore
                <button type="button" @click="showTipsModal = true"
                    class="btn btn-xs btn-outline btn-primary rounded-full px-2.5 ml-1.5 flex items-center gap-1 font-semibold text-[10px]">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-3 w-3" fill="none" viewBox="0 0 24 24"
                        stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5"
                            d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                    Writing Guide
                </button>
            </h3>
            <span class="text-xs text-base-content/60">Supports large settings/novels</span>
        </div>

        <!-- Encoding selection -->
        <div class="flex items-center gap-2 mt-2">
            <span class="text-sm">File Encoding:</span>
            <select v-model="encoding" class="select select-sm select-bordered w-32">
                <option v-for="enc in encodings" :key="enc" :value="enc">{{ enc }}</option>
            </select>
        </div>

        <!-- Drop & Upload Zone -->
        <div @click="triggerFileSelect" @dragover.prevent="isDragging = true" @dragleave.prevent="isDragging = false"
            @drop.prevent="handleDrop" :class="[
                'border-2 border-dashed rounded-2xl p-6 text-center cursor-pointer transition-all duration-300 flex flex-col items-center justify-center gap-3',
                isDragging ? 'border-primary bg-primary/10' : '',
                !isDragging && (uploadedFileName || modelValue) ? 'border-success/40 bg-success/5 hover:bg-success/10' : 'border-base-300 bg-base-200/20 hover:bg-base-200/50'
            ]">
            <input type="file" ref="fileInput" accept=".txt" class="hidden" @change="handleFileChange" />

            <!-- State 1: Reading file -->
            <template v-if="isReadingFile">
                <div class="flex flex-col items-center justify-center gap-2 py-2">
                    <span class="loading loading-spinner loading-lg text-primary"></span>
                    <p class="text-sm font-bold text-base-content/80">Reading and parsing file...</p>
                </div>
            </template>

            <!-- State 2: Freshly uploaded file in current session -->
            <template v-else-if="uploadedFileName">
                <div class="p-3 bg-success/20 text-success rounded-full">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24"
                        stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                            d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                </div>
                <div>
                    <p class="font-bold text-sm text-success">Local file loaded: "{{ uploadedFileName }}"</p>
                    <p class="text-xs text-base-content/60 mt-1">Total: {{ charCount.toLocaleString() }} chars.</p>
                    <p class="text-xs text-base-content/70 mt-2 max-w-md mx-auto leading-relaxed">
                        👉 <strong>Next Step</strong>: Please click <strong class="text-primary">"Save Changes"</strong> (or
                        "Create Character") at the bottom of the page to save. The system will start background indexing after saving.
                    </p>
                    <div class="flex items-center justify-center gap-3 mt-2">
                        <span class="text-[11px] text-primary/80 hover:underline">Click or drag new file to replace</span>
                        <span class="text-base-content/20">|</span>
                        <button @click.stop="downloadLore" type="button"
                            class="text-[11px] text-success hover:underline flex items-center gap-1 font-semibold">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 inline mr-0.5" fill="none"
                                viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                                    d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                            </svg>
                            Download/Backup Lore
                        </button>
                        <span class="text-base-content/20">|</span>
                        <button @click.stop="clearLore" type="button"
                            class="text-[11px] text-error hover:underline flex items-center gap-1 font-semibold">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24"
                                stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                                    d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                            Clear and cancel upload
                        </button>
                    </div>
                </div>
            </template>

            <!-- State 3: Already has existing text from backend/database -->
            <template v-else-if="modelValue">
                <div class="p-3 bg-primary/10 text-primary rounded-full">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24"
                        stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                            d="M8 7v8a2 2 0 002 2h6M8 7V5a2 2 0 012-2h4.586a1 1 0 01.707.293l4.414 4.414a1 1 0 01.293.707V15a2 2 0 01-2 2h-2M8 7H6a2 2 0 00-2 2v10a2 2 0 002 2h8a2 2 0 002-2v-2" />
                    </svg>
                </div>
                <div>
                    <p class="font-bold text-sm">Lore content loaded</p>
                    <p class="text-xs text-base-content/60 mt-1">Current lore contains {{ charCount.toLocaleString() }}
                        chars. Drag or click to upload a new file to replace it.</p>
                    <div class="flex items-center justify-center gap-3 mt-2">
                        <span class="text-[11px] text-primary/80 hover:underline">Click or drag new file to replace</span>
                        <span class="text-base-content/20">|</span>
                        <button @click.stop="downloadLore" type="button"
                            class="text-[11px] text-success hover:underline flex items-center gap-1 font-semibold">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 inline mr-0.5" fill="none"
                                viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                                    d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                            </svg>
                            Download/Backup Lore
                        </button>
                        <span class="text-base-content/20">|</span>
                        <button @click.stop="clearLore" type="button"
                            class="text-[11px] text-error hover:underline flex items-center gap-1 font-semibold">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24"
                                stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                                    d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                            Clear current lore
                        </button>
                    </div>
                </div>
            </template>

            <!-- State 4: Empty / No file yet -->
            <template v-else>
                <div class="p-3 bg-primary/10 text-primary rounded-full">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24"
                        stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                            d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                    </svg>
                </div>
                <div>
                    <p class="font-bold text-sm">Drag and drop a <span class="text-primary">.txt</span> file here, or
                        click to browse</p>
                    <p class="text-xs text-base-content/50 mt-1">UTF-8 plain text file with setting details, wiki pages,
                        or background stories</p>
                </div>
            </template>
        </div>

        <!-- Local Error Notification -->
        <div v-if="localError"
            class="alert alert-error shadow-sm rounded-xl py-2 px-4 text-xs font-semibold flex gap-2">
            <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-4 w-4" fill="none"
                viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span>{{ localError }}</span>
        </div>



        <!-- Large text warning notices -->
        <div v-if="isLargeText"
            class="alert alert-warning shadow-md rounded-2xl p-4 flex flex-col items-start gap-2 border border-warning/30 bg-warning/10 text-warning-content">
            <div class="flex items-center gap-2 font-bold text-sm text-warning">
                <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-5 w-5" fill="none"
                    viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                        d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                </svg>
                <span>Large Text - Read Only Preview</span>
            </div>
            <p class="text-xs leading-relaxed opacity-95 text-base-content">
                This lore contains <strong>{{ charCount.toLocaleString() }}</strong> characters. To keep the page responsive, read-only preview is enabled (showing the first 5,000 characters).
                <br />
                To make changes, please edit your local .txt file and re-upload here. The complete content will be submitted upon saving.
            </p>
        </div>

        <!-- Indexing Status Panel -->
        <div v-if="status && status !== 'pending'"
            class="rounded-xl border border-base-200 bg-base-200/10 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-inner">
            <div class="flex items-center gap-3">
                <!-- Status Badges -->
                <div v-if="status === 'indexing'" class="flex items-center gap-2 text-warning font-semibold text-sm">
                    <span class="loading loading-ring loading-md text-warning"></span>
                    <span>⌛ Indexing character lore...</span>
                </div>
                <div v-else-if="status === 'success'"
                    class="flex items-center gap-2 text-success font-semibold text-sm">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-success" viewBox="0 0 20 20"
                        fill="currentColor">
                        <path fill-rule="evenodd"
                            d="M10 18a8 8 0 100-16 3 3 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                            clip-rule="evenodd" />
                    </svg>
                    <span>✅ Lore indexed successfully</span>
                </div>
                <div v-else-if="status === 'failed'" class="flex flex-col gap-1">
                    <div class="flex items-center gap-2 text-error font-semibold text-sm">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-error" viewBox="0 0 20 20"
                            fill="currentColor">
                            <path fill-rule="evenodd"
                                d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z"
                                clip-rule="evenodd" />
                        </svg>
                        <span>❌ Failed to index lore</span>
                    </div>
                    <span class="text-xs text-base-content/60 font-mono ml-7 max-w-lg break-words">{{ error }}</span>
                </div>
            </div>

            <button v-if="status === 'failed'" @click="emit('retry')" type="button"
                class="btn btn-outline btn-error btn-xs rounded-lg px-3 self-start sm:self-center">
                Retry
            </button>
        </div>

        <!-- Editable Preview Text Area -->
        <div class="relative w-full">
            <textarea v-model="displayedText" :readonly="isLargeText"
                class="textarea textarea-bordered w-full h-64 rounded-2xl focus:textarea-primary transition-all duration-300 font-mono text-sm leading-relaxed p-4 pr-12"
                :class="isLargeText ? 'bg-base-200/50 text-base-content/60 cursor-not-allowed' : ''"
                placeholder="Type or paste the character's background settings/wiki details here directly, or drag and drop/upload a .txt file above (upload is recommended for large texts)..."></textarea>

            <!-- Character count floating badge -->
            <div
                class="absolute bottom-4 right-4 bg-base-300/80 text-base-content/70 text-xs px-2.5 py-1 rounded-full font-semibold">
                {{ charCount.toLocaleString() }} chars
            </div>
        </div>

        <!-- Tips Modal -->
        <dialog class="modal" :class="{ 'modal-open': showTipsModal }">
            <div class="modal-box max-w-lg rounded-2xl border border-base-300 shadow-2xl p-6">
                <h3
                    class="font-extrabold text-lg flex items-center gap-2 mb-4 bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                    💡 Character Lore Writing & Upload Guide
                </h3>
                <div class="flex flex-col gap-4">
                    <div class="bg-success/5 p-4 rounded-2xl border border-success/10">
                        <h4 class="font-bold text-success flex items-center gap-1.5 mb-2 text-sm">
                            <svg xmlns="http://www.w3.org/2000/svg"
                                class="h-4.5 w-4.5 inline-block text-success align-text-bottom" fill="none"
                                viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5"
                                    d="M5 13l4 4L19 7" />
                            </svg>
                            Recommended Content:
                        </h4>
                        <ul class="list-disc pl-5 space-y-1.5 text-xs leading-relaxed text-base-content/80">
                            <li>Unique character backgrounds, private secrets, and custom personality traits.</li>
                            <li>Original fanfiction plots, unique world-building, and magic/power systems.</li>
                            <li>Rare or private setting references that the model wouldn't know by default.</li>
                        </ul>
                    </div>
                    <div class="bg-error/5 p-4 rounded-2xl border border-error/10">
                        <h4 class="font-bold text-error flex items-center gap-1.5 mb-2 text-sm">
                            <svg xmlns="http://www.w3.org/2000/svg"
                                class="h-4.5 w-4.5 inline-block text-error align-text-bottom" fill="none"
                                viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5"
                                    d="M6 18L18 6M6 6l12 12" />
                            </svg>
                            Content to Avoid:
                        </h4>
                        <ul class="list-disc pl-5 space-y-1.5 text-xs leading-relaxed text-base-content/80">
                            <li>Common knowledge or famous public books (e.g., full original text of classical novels).</li>
                            <li>The AI model already knows public knowledge; describe it in the Character Prompt instead.</li>
                            <li>Avoid stuffing large blocks of irrelevant text. The cleaner and more precise the lore, the better the AI's recall.</li>
                        </ul>
                    </div>
                    <p
                        class="text-xs opacity-75 leading-relaxed bg-base-200/50 p-3 rounded-2xl border border-base-300/40">
                        ℹ️ <strong>How It Works & Editing Rules</strong>:
                        <br />
                        1. <strong>Input Options</strong>: You can type or paste settings directly in the box below, or drag and drop/upload a <code>.txt</code> plain text file above.
                        <br />
                        2. <strong>Size Limit & Lag Protection</strong>: If the text is under 50,000 characters, you can edit it directly in the box below. For texts over 50,000 characters, it will automatically switch to read-only preview mode to prevent browser lag.
                        <br />
                        3. <strong>Vector Database Indexing</strong>: Clicking "Save Changes" (or "Create Character") at the bottom of the page will automatically start background vector database indexing.
                    </p>
                </div>
                <div class="modal-action">
                    <button type="button" class="btn btn-primary rounded-xl px-6"
                        @click="showTipsModal = false">Got it</button>
                </div>
            </div>
            <form method="dialog" class="modal-backdrop">
                <button type="button" @click="showTipsModal = false">close</button>
            </form>
        </dialog>
    </div>
</template>

<style scoped></style>

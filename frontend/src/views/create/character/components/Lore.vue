<script setup>
import { BookOpen, Check, CircleCheck, CircleX, CloudUpload, Download, Info, Lightbulb, Trash2, TriangleAlert, X } from '@lucide/vue'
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
    },
    fieldError: {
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
const encoding = ref('utf-8')
const encodings = ['utf-8', 'gbk', 'big5', 'shift-jis']

// Re-read and re-decode the file automatically when the user changes the encoding
watch(encoding, () => {
    if (currentFile.value) {
        processFile(currentFile.value)
    }
})

const charCount = computed(() => modelValue.value ? modelValue.value.length : 0)

// 上限以后端为准：必须和 backend/web/models/character.py 里的 LORE_MAX_CHARS 保持一致。
// 这里只是提前提示，真正的拦截在后端
const LORE_MAX_CHARS = 200000
const isOverLimit = computed(() => charCount.value > LORE_MAX_CHARS)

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
    uploadedFileName.value = ''
    if (!file.name.endsWith('.txt')) {
        localError.value = 'Only .txt files are supported for Lore upload.'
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
                <BookOpen class="h-6 w-6 text-primary" />
                Character Lore
                <button type="button" @click="showTipsModal = true"
                    class="btn btn-xs btn-outline btn-primary px-2.5 ml-1.5 flex items-center gap-1 font-semibold text-[10px]">
                    <Info class="h-4 w-4" />
                    Writing Guide
                </button>
            </h3>
            <span class="text-xs text-base-content/60">Up to {{ LORE_MAX_CHARS.toLocaleString() }} characters</span>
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
                'border-2 border-dashed rounded-box p-6 text-center cursor-pointer transition-all duration-300 flex flex-col items-center justify-center gap-3',
                isDragging ? 'border-primary bg-primary/10' : '',
                !isDragging && uploadedFileName ? 'border-success/40 bg-success/5 hover:bg-success/10' : 'border-base-300 bg-base-200/20 hover:bg-base-200/50'
            ]">
            <input type="file" ref="fileInput" accept=".txt" class="hidden" @change="handleFileChange" />

            <!-- State 1: Reading file -->
            <template v-if="isReadingFile">
                <div class="flex flex-col items-center justify-center gap-2 py-2">
                    <span class="loading loading-spinner loading-lg text-primary"></span>
                    <p class="text-sm font-bold text-base-content/80">Reading and parsing file...</p>
                </div>
            </template>

            <!-- State 2: Freshly uploaded file loaded -->
            <template v-else-if="uploadedFileName">
                <div class="p-3 bg-success/20 text-success rounded-full">
                    <CircleCheck class="h-8 w-8" />
                </div>

                <div>
                    <p class="font-bold text-sm text-success">Local file loaded: "{{ uploadedFileName }}"</p>
                    <p class="text-xs text-base-content/60 mt-1">Total: {{ charCount.toLocaleString() }} chars.</p>
                    <p class="text-xs text-base-content/70 mt-2 max-w-md mx-auto leading-relaxed">
                        <strong>Next step</strong>: Please click <strong class="text-primary">"Save Changes"</strong> (or
                        "Create Character") at the bottom of the page to save. The system will start background indexing after saving.
                    </p>

                    <div class="flex items-center justify-center gap-3 mt-2">
                        <span class="text-[11px] text-primary/80 hover:underline">Click or drag new file to replace</span>
                        <span class="text-base-content/20">|</span>
                        <button @click.stop="downloadLore" type="button"
                            class="text-[11px] text-success hover:underline flex items-center gap-1 font-semibold">
                            <Download class="h-4 w-4 inline mr-0.5" />
                            Download/Backup Lore
                        </button>
                        <span class="text-base-content/20">|</span>
                        <button @click.stop="clearLore" type="button"
                            class="text-[11px] text-error hover:underline flex items-center gap-1 font-semibold">
                            <Trash2 class="h-4 w-4" />
                            Clear lore
                        </button>
                    </div>
                </div>
            </template>

            <!-- State 3: Empty / Dropzone ready -->
            <template v-else>
                <div class="p-3 bg-primary/10 text-primary rounded-full">
                    <CloudUpload class="h-8 w-8" />
                </div>
                <div>
                    <p class="font-bold text-sm">Drag and drop a <span class="text-primary">.txt</span> file here, or
                        click to browse</p>
                    <p class="text-xs text-base-content/50 mt-1">UTF-8 plain text file with setting details, wiki pages,
                        or background stories</p>
                </div>
            </template>
        </div>

        <!-- Local / Server Field Error Notification -->
        <div v-if="localError || fieldError" role="alert" :data-error-field="'true'"
            class="alert alert-error py-2 px-4 text-xs font-semibold flex gap-2">
            <CircleX class="shrink-0 h-4 w-4" />
            <span>{{ localError || fieldError }}</span>
        </div>

        <!-- Over the length limit: the server will refuse to save it -->
        <div v-if="isOverLimit" class="alert alert-error py-2 px-4 text-xs font-semibold flex gap-2">
            <CircleX class="shrink-0 h-4 w-4" />
            <span>
                Lore is {{ charCount.toLocaleString() }} characters, over the {{ LORE_MAX_CHARS.toLocaleString() }} limit.
                Keep the facts the character needs and remove the rest, otherwise it can't be saved.
            </span>
        </div>

        <!-- Large text warning notices -->
        <div v-if="isLargeText"
            class="alert alert-warning p-4 flex flex-col items-start gap-2 border border-warning/30 bg-warning/10 text-warning-content">
            <div class="flex items-center gap-2 font-bold text-sm text-warning">
                <TriangleAlert class="shrink-0 h-6 w-6" />
                <span>Large Text - Read Only Preview</span>
            </div>
            <p class="text-xs leading-relaxed opacity-95 text-base-content">
                This lore contains <strong>{{ charCount.toLocaleString() }}</strong> characters. To keep the page responsive, read-only preview is enabled (showing the first 5,000 characters).
                <br />
                To make changes, please edit your local .txt file and re-upload here. The complete content will be submitted upon saving.
            </p>
            <!-- The preview is read-only, so this is the only way to remove a saved large lore -->
            <button @click="clearLore" type="button"
                class="text-xs text-error hover:underline flex items-center gap-1 font-semibold">
                <Trash2 class="h-4 w-4" />
                Clear lore
            </button>
        </div>

        <!-- Indexing Status Panel -->
        <div v-if="status && status !== 'pending'"
            class="rounded-box border border-base-200 bg-base-200/10 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div class="flex items-center gap-3">
                <!-- Status Badges -->
                <div v-if="status === 'indexing'" class="flex items-center gap-2 text-warning font-semibold text-sm">
                    <span class="loading loading-ring loading-md text-warning"></span>
                    <span>Indexing character lore...</span>
                </div>
                <div v-else-if="status === 'success'"
                    class="flex items-center gap-2 text-success font-semibold text-sm">
                    <CircleCheck class="h-6 w-6 text-success" />
                    <span>Lore indexed successfully</span>
                </div>
                <div v-else-if="status === 'failed'" class="flex flex-col gap-1">
                    <div class="flex items-center gap-2 text-error font-semibold text-sm">
                        <CircleX class="h-6 w-6 text-error" />
                        <span>Failed to index lore</span>
                    </div>
                    <span class="text-xs text-base-content/60 font-mono ml-7 max-w-lg break-words">{{ error }}</span>
                </div>
            </div>

            <button v-if="status === 'failed'" @click="emit('retry')" type="button"
                class="btn btn-outline btn-error btn-xs px-3 self-start sm:self-center">
                Retry
            </button>
        </div>

        <!-- Editable Preview Text Area -->
        <div class="relative w-full">
            <textarea v-model="displayedText" :readonly="isLargeText"
                class="textarea textarea-bordered w-full h-64 focus:textarea-primary transition-all duration-300 font-mono text-sm leading-relaxed p-4 pr-12"
                :class="isLargeText ? 'bg-base-200/50 text-base-content/60 cursor-not-allowed' : ''"
                placeholder="Type or paste the character's background settings/wiki details here directly, or drag and drop/upload a .txt file above (upload is recommended for large texts)..."></textarea>

            <!-- Character count floating badge -->
            <div
                class="absolute bottom-4 right-4 bg-base-300/80 text-base-content/70 text-xs px-2.5 py-1 rounded-selector font-semibold">
                {{ charCount.toLocaleString() }} chars
            </div>
        </div>

        <!-- Tips Modal -->
        <dialog class="modal" :class="{ 'modal-open': showTipsModal }">
            <div class="modal-box max-w-lg border border-base-300 shadow-2xl p-6">
                <h3
                    class="font-extrabold text-lg flex items-center gap-2 mb-4 bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                    <Lightbulb class="w-6 h-6 text-primary shrink-0" />
                    Character Lore Writing & Upload Guide
                </h3>
                <div class="flex flex-col gap-4">
                    <div class="bg-success/5 p-4 rounded-box border border-success/10">
                        <h4 class="font-bold text-success flex items-center gap-1.5 mb-2 text-sm">
                            <Check class="h-4 w-4 text-success align-text-bottom" />
                            Recommended Content:
                        </h4>
                        <ul class="list-disc pl-5 space-y-1.5 text-xs leading-relaxed text-base-content/80">
                            <li>Unique character backgrounds, private secrets, and custom personality traits.</li>
                            <li>Original fanfiction plots, unique world-building, and magic/power systems.</li>
                            <li>Rare or private setting references that the model wouldn't know by default.</li>
                        </ul>
                    </div>
                    <div class="bg-error/5 p-4 rounded-box border border-error/10">
                        <h4 class="font-bold text-error flex items-center gap-1.5 mb-2 text-sm">
                            <X class="h-4 w-4 text-error align-text-bottom" />
                            Content to Avoid:
                        </h4>
                        <ul class="list-disc pl-5 space-y-1.5 text-xs leading-relaxed text-base-content/80">
                            <li>Common knowledge or famous public books (e.g., full original text of classical novels).</li>
                            <li>The AI model already knows public knowledge; describe it in the Character Prompt instead.</li>
                            <li>Avoid stuffing large blocks of irrelevant text. The cleaner and more precise the lore, the better the AI's recall.</li>
                        </ul>
                    </div>
                    <p
                        class="text-xs opacity-75 leading-relaxed bg-base-200/50 p-3 rounded-box border border-base-300/40">
                        <Info class="w-4 h-4 inline-block align-text-bottom" /> <strong>How It Works & Editing Rules</strong>:
                        <br />
                        1. <strong>Input Options</strong>: You can type or paste settings directly in the box below, or drag and drop/upload a <code>.txt</code> plain text file above.
                        <br />
                        2. <strong>Size Limit &amp; Lag Protection</strong>: Lore can be up to {{ LORE_MAX_CHARS.toLocaleString() }} characters. If the text is under 50,000 characters, you can edit it directly in the box below. For texts over 50,000 characters, it will automatically switch to read-only preview mode to prevent browser lag.
                        <br />
                        3. <strong>Vector Database Indexing</strong>: Clicking "Save Changes" (or "Create Character") at the bottom of the page will automatically start background vector database indexing.
                    </p>
                </div>
                <div class="modal-action">
                    <button type="button" class="btn btn-primary px-6"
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

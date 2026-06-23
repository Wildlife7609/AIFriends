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
    return modelValue.value && modelValue.value.length > 50000
})

const displayedText = computed({
    get() {
        if (isLargeText.value) {
            return modelValue.value.substring(0, 5000) + '\n\n... [设定书内容过长，已在前端截断显示以防卡顿。保存后会完整上传服务器并生成索引]'
        }
        return modelValue.value
    },
    set(val) {
        if (!isLargeText.value) {
            modelValue.value = val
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
</script>

<template>
    <div class="form-control w-full flex flex-col gap-4">
        <div class="flex items-center justify-between border-b border-base-200 pb-2 mb-1">
            <h3 class="text-lg font-bold flex items-center gap-2">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20" fill="currentColor">
                    <path d="M9 4.804A7.968 7.968 0 005.5 4c-1.255 0-2.443.29-3 .804v10A8 8 0 015.5 14c1.255 0 2.443.29 3 .804v-10zM11 4.804A7.968 7.968 0 0114.5 4c-1.255 0-2.443.29-3 .804v10a8 8 0 00-3.5-1c-1.255 0-2.443.29-3 .804v-10z" />
                </svg>
                Character Lore (设定书)
            </h3>
            <span class="text-xs text-base-content/60">Supports large settings/novels</span>
        </div>
        
        <!-- 编码选择 -->
        <div class="flex items-center gap-2 mt-2">
            <span class="text-sm">文件编码：</span>
            <select v-model="encoding" class="select select-sm select-bordered w-32">
                <option v-for="enc in encodings" :key="enc" :value="enc">{{ enc }}</option>
            </select>
        </div>

        <!-- Drop & Upload Zone -->
        <div 
            @click="triggerFileSelect"
            @dragover.prevent="isDragging = true"
            @dragleave.prevent="isDragging = false"
            @drop.prevent="handleDrop"
            :class="[
                'border-2 border-dashed rounded-2xl p-6 text-center cursor-pointer transition-all duration-300 flex flex-col items-center justify-center gap-3',
                isDragging ? 'border-primary bg-primary/10' : '',
                !isDragging && (uploadedFileName || modelValue) ? 'border-success/40 bg-success/5 hover:bg-success/10' : 'border-base-300 bg-base-200/20 hover:bg-base-200/50'
            ]"
        >
            <input 
                type="file" 
                ref="fileInput" 
                accept=".txt" 
                class="hidden" 
                @change="handleFileChange" 
            />
            
            <!-- State 1: Reading file -->
            <template v-if="isReadingFile">
                <div class="flex flex-col items-center justify-center gap-2 py-2">
                    <span class="loading loading-spinner loading-lg text-primary"></span>
                    <p class="text-sm font-bold text-base-content/80">正在读取并解析文件... (Reading file...)</p>
                </div>
            </template>

            <!-- State 2: Freshly uploaded file in current session -->
            <template v-else-if="uploadedFileName">
                <div class="p-3 bg-success/20 text-success rounded-full">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                </div>
                <div>
                    <p class="font-bold text-sm text-success">已读取本地文件: "{{ uploadedFileName }}"</p>
                    <p class="text-xs text-base-content/60 mt-1">共计 {{ charCount.toLocaleString() }} 字符。</p>
                    <p class="text-xs text-base-content/70 mt-2 max-w-md mx-auto leading-relaxed">
                        👉 <strong>下一步提示</strong>：请点击页面底部的 <strong class="text-primary">"Save Changes"</strong> (或 "Create Character") 按钮以提交并保存至服务器。保存后，系统会自动开始进行后台向量数据库索引。
                    </p>
                    <div class="flex items-center justify-center gap-3 mt-2">
                        <span class="text-[11px] text-primary/80 hover:underline">点击或拖拽新文件可重新替换</span>
                        <span class="text-base-content/20">|</span>
                        <button 
                            @click.stop="clearLore" 
                            type="button" 
                            class="text-[11px] text-error hover:underline flex items-center gap-1 font-semibold"
                        >
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                            清除并取消上传
                        </button>
                    </div>
                </div>
            </template>

            <!-- State 3: Already has existing text from backend/database -->
            <template v-else-if="modelValue">
                <div class="p-3 bg-primary/10 text-primary rounded-full">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 7v8a2 2 0 002 2h6M8 7V5a2 2 0 012-2h4.586a1 1 0 01.707.293l4.414 4.414a1 1 0 01.293.707V15a2 2 0 01-2 2h-2M8 7H6a2 2 0 00-2 2v10a2 2 0 002 2h8a2 2 0 002-2v-2" />
                    </svg>
                </div>
                <div>
                    <p class="font-bold text-sm">当前已加载设定书内容</p>
                    <p class="text-xs text-base-content/60 mt-1">当前设定书包含 {{ charCount.toLocaleString() }} 字符。若要更新，请拖拽或点击上传新文件进行替换。</p>
                    <div class="flex items-center justify-center gap-3 mt-2">
                        <span class="text-[11px] text-primary/80 hover:underline">点击或拖拽新文件可替换</span>
                        <span class="text-base-content/20">|</span>
                        <button 
                            @click.stop="clearLore" 
                            type="button" 
                            class="text-[11px] text-error hover:underline flex items-center gap-1 font-semibold"
                        >
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                            清除当前设定书
                        </button>
                    </div>
                </div>
            </template>

            <!-- State 4: Empty / No file yet -->
            <template v-else>
                <div class="p-3 bg-primary/10 text-primary rounded-full">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                    </svg>
                </div>
                <div>
                    <p class="font-bold text-sm">Drag and drop a <span class="text-primary">.txt</span> file here, or click to browse</p>
                    <p class="text-xs text-base-content/50 mt-1">UTF-8 plain text file with setting details, wiki pages, or background stories</p>
                </div>
            </template>
        </div>

        <!-- Local Error Notification -->
        <div v-if="localError" class="alert alert-error shadow-sm rounded-xl py-2 px-4 text-xs font-semibold flex gap-2">
            <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-4 w-4" fill="none" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span>{{ localError }}</span>
        </div>



        <!-- Large text warning notices -->
        <div v-if="isLargeText" class="alert alert-warning shadow-md rounded-2xl p-4 flex flex-col items-start gap-2 border border-warning/30 bg-warning/10 text-warning-content">
            <div class="flex items-center gap-2 font-bold text-sm text-warning">
                <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-5 w-5" fill="none" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                </svg>
                <span>设定书字数较多 - 只读预览模式 (Large Text - Read Only Preview)</span>
            </div>
            <p class="text-xs leading-relaxed opacity-95 text-base-content">
                该设定书包含 <strong>{{ charCount.toLocaleString() }}</strong> 字符。为了保证网页流畅不卡顿，已启用只读预览（文本框内仅显示前 5,000 字）。
                <br />
                如需修改设定，请直接修改本地的 .txt 文件并重新在此上传。保存时会自动提交完整内容。
            </p>
        </div>

        <!-- Indexing Status Panel -->
        <div v-if="status && status !== 'pending'" class="rounded-xl border border-base-200 bg-base-200/10 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-inner">
            <div class="flex items-center gap-3">
                <!-- Status Badges -->
                <div v-if="status === 'indexing'" class="flex items-center gap-2 text-warning font-semibold text-sm">
                    <span class="loading loading-ring loading-md text-warning"></span>
                    <span>⌛ 设定书正在生成向量索引中... (Indexing...)</span>
                </div>
                <div v-else-if="status === 'success'" class="flex items-center gap-2 text-success font-semibold text-sm">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-success" viewBox="0 0 20 20" fill="currentColor">
                        <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 3 3 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd" />
                    </svg>
                    <span>✅ 设定书已成功索引</span>
                </div>
                <div v-else-if="status === 'failed'" class="flex flex-col gap-1">
                    <div class="flex items-center gap-2 text-error font-semibold text-sm">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-error" viewBox="0 0 20 20" fill="currentColor">
                            <path fill-rule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z" clip-rule="evenodd" />
                        </svg>
                        <span>❌ 生成向量索引失败</span>
                    </div>
                    <span class="text-xs text-base-content/60 font-mono ml-7 max-w-lg break-words">{{ error }}</span>
                </div>
            </div>
            
            <button 
                v-if="status === 'failed'" 
                @click="emit('retry')"
                type="button"
                class="btn btn-outline btn-error btn-xs rounded-lg px-3 self-start sm:self-center"
            >
                重试 (Retry)
            </button>
        </div>

        <!-- Editable Preview Text Area -->
        <div class="relative w-full">
            <textarea 
                v-model="displayedText" 
                :readonly="isLargeText"
                class="textarea textarea-bordered w-full h-64 rounded-2xl focus:textarea-primary transition-all duration-300 font-mono text-sm leading-relaxed p-4 pr-12" 
                :class="isLargeText ? 'bg-base-200/50 text-base-content/60 cursor-not-allowed' : ''"
                placeholder="Click upload above or type/paste your setting book here directly..."
            ></textarea>
            
            <!-- Character count floating badge -->
            <div class="absolute bottom-4 right-4 bg-base-300/80 text-base-content/70 text-xs px-2.5 py-1 rounded-full font-semibold">
                {{ charCount.toLocaleString() }} chars
            </div>
        </div>
    </div>
</template>

<style scoped></style>

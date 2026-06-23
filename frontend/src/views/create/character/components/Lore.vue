<script setup>
import { ref, computed } from 'vue'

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
const localError = ref('')
const localSuccess = ref('')
const encoding = ref('utf-8')
const encodings = ['utf-8', 'gbk', 'big5', 'shift-jis']

const charCount = computed(() => modelValue.value ? modelValue.value.length : 0)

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
    if (!file.name.endsWith('.txt')) {
        localError.value = 'Only .txt files are supported for Lore upload.'
        setTimeout(() => {
            localError.value = ''
        }, 5000)
        return
    }

    const reader = new FileReader()
    reader.onload = (e) => {
        const buffer = e.target?.result
        if (buffer instanceof ArrayBuffer) {
            const decoder = new TextDecoder(encoding.value)
            modelValue.value = decoder.decode(buffer)
            localSuccess.value = `Successfully imported "${file.name}"!`
            setTimeout(() => {
                localSuccess.value = ''
            }, 5000)
        }
    }
    reader.onerror = () => {
        localError.value = 'Failed to read file.'
    }
    reader.readAsArrayBuffer(file)
}
</script>

<template>
    <div class="form-control w-full flex flex-col gap-4">
        <label class="label">
            <span class="label-text font-bold text-base flex items-center gap-2">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20" fill="currentColor">
                    <path d="M9 4.804A7.968 7.968 0 005.5 4c-1.255 0-2.443.29-3 .804v10A8 8 0 015.5 14c1.255 0 2.443.29 3 .804v-10zM11 4.804A7.968 7.968 0 0114.5 4c1.255 0 2.443.29 3 .804v10a8 8 0 00-3.5-1c-1.255 0-2.443.29-3 .804v-10z" />
                </svg>
                Character Lore (设定书)
            </span>
            <span class="label-text-alt text-base-content/60">Supports large settings/novels</span>
        </label>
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
                'border-2 border-dashed rounded-2xl p-6 text-center cursor-pointer transition-all duration-300 flex flex-col items-center justify-center gap-3 bg-base-200/20 hover:bg-base-200/50',
                isDragging ? 'border-primary bg-primary/10' : 'border-base-300'
            ]"
        >
            <input 
                type="file" 
                ref="fileInput" 
                accept=".txt" 
                class="hidden" 
                @change="handleFileChange" 
            />
            
            <div class="p-3 bg-primary/10 text-primary rounded-full">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                </svg>
            </div>
            
            <div>
                <p class="font-bold text-sm">Drag and drop a <span class="text-primary">.txt</span> file here, or click to browse</p>
                <p class="text-xs text-base-content/50 mt-1">UTF-8 plain text file with setting details, wiki pages, or background stories</p>
            </div>
        </div>

        <!-- Local Error Notification -->
        <div v-if="localError" class="alert alert-error shadow-sm rounded-xl py-2 px-4 text-xs font-semibold flex gap-2">
            <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-4 w-4" fill="none" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span>{{ localError }}</span>
        </div>

        <!-- Local Success Notification -->
        <div v-if="localSuccess" class="alert alert-success shadow-sm rounded-xl py-2 px-4 text-xs font-semibold flex gap-2">
            <svg xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-4 w-4" fill="none" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span>{{ localSuccess }}</span>
        </div>

        <!-- Indexing Status Panel -->
        <div v-if="status && status !== 'pending'" class="rounded-xl border border-base-200 bg-base-200/10 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-inner">
            <div class="flex items-center gap-3">
                <!-- Status Badges -->
                <div v-if="status === 'indexing'" class="flex items-center gap-2 text-warning font-semibold text-sm">
                    <span class="loading loading-ring loading-md text-warning"></span>
                    <span>⌛ 设定书正在生成向量索引中...</span>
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
                v-model="modelValue" 
                class="textarea textarea-bordered w-full h-64 rounded-2xl focus:textarea-primary transition-colors font-mono text-sm leading-relaxed p-4 pr-12" 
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

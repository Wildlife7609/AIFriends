<script setup>
import { useToastStore } from '@/stores/toast'

const toast = useToastStore()
</script>

<template>
    <!-- 放到 body 下、层级最高：聊天窗口（z-[9999]）和图片放大（z-[100000]）打开时也能看到 -->
    <Teleport to="body">
    <div v-if="toast.visible" class="toast toast-top mt-16 z-[200000] left-1/2 -translate-x-1/2">
        <div class="alert shadow-2xl flex items-center gap-3 px-6 py-4 rounded-full"
            :class="toast.type === 'success' ? 'alert-success text-success-content' : 'alert-error text-error-content'">
            <svg v-if="toast.type === 'success'" xmlns="http://www.w3.org/2000/svg"
                class="stroke-current shrink-0 h-6 w-6" fill="none" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <svg v-else xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-6 w-6" fill="none"
                viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <span class="font-bold text-sm">{{ toast.message }}</span>
        </div>
    </div>
    </Teleport>
</template>

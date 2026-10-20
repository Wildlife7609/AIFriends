<script setup>
import { useToastStore } from '@/stores/toast'

const toast = useToastStore()

// success: an action worked · warning: works differently / needs something from the user · error: it failed
const TYPE_CLASS = {
    success: 'alert-success text-success-content',
    warning: 'alert-warning text-warning-content',
    error: 'alert-error text-error-content',
}
</script>

<template>
    <!-- 放到 body 下、层级最高：聊天窗口（z-[9999]）和图片放大（z-[100000]）打开时也能看到 -->
    <Teleport to="body">
    <div v-if="toast.visible" class="toast toast-top mt-16 z-[200000] left-1/2 -translate-x-1/2">
        <div class="alert shadow-2xl flex items-center gap-3 px-6 py-4" :class="TYPE_CLASS[toast.type] || TYPE_CLASS.error">
            <svg v-if="toast.type === 'success'" xmlns="http://www.w3.org/2000/svg"
                class="stroke-current shrink-0 h-6 w-6" fill="none" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <svg v-else-if="toast.type === 'warning'" xmlns="http://www.w3.org/2000/svg"
                class="stroke-current shrink-0 h-6 w-6" fill="none" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                    d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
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

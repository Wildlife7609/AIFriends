<script setup>
import { CircleCheck, CircleX, TriangleAlert } from '@lucide/vue'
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
            <CircleCheck v-if="toast.type === 'success'" class="shrink-0 h-6 w-6" />
            <TriangleAlert v-else-if="toast.type === 'warning'" class="shrink-0 h-6 w-6" />
            <CircleX v-else class="shrink-0 h-6 w-6" />
            <span class="font-bold text-sm">{{ toast.message }}</span>
        </div>
    </div>
    </Teleport>
</template>

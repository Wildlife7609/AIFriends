<script setup>
import { useConfirmStore } from '@/stores/confirm'

const confirm = useConfirmStore()
</script>

<template>
    <!-- 放到 body 下：在聊天窗口（z-[9999]）之上，在提示（z-[200000]）之下 -->
    <Teleport to="body">
        <div v-if="confirm.visible" class="modal modal-open z-[150000]" role="dialog" aria-modal="true"
            @keydown.esc="confirm.answer(false)">
            <div class="modal-box rounded-3xl">
                <h3 class="font-bold text-lg">{{ confirm.title }}</h3>
                <p class="py-4 text-base-content/80 whitespace-pre-line">{{ confirm.message }}</p>
                <div class="modal-action">
                    <button class="btn btn-ghost rounded-full" @click="confirm.answer(false)">Cancel</button>
                    <button class="btn rounded-full" :class="confirm.danger ? 'btn-error' : 'btn-primary'"
                        @click="confirm.answer(true)">{{ confirm.confirmText }}</button>
                </div>
            </div>
            <div class="modal-backdrop" @click="confirm.answer(false)"></div>
        </div>
    </Teleport>
</template>

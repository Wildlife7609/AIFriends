<script setup>
defineProps({
    character: {
        type: Object,
        required: true
    },
    isTyping: {
        type: Boolean,
        default: false
    }
})
</script>

<template>
    <div class="flex items-center gap-3 flex-1 min-w-0">
        <div class="avatar shrink-0 relative">
            <div class="w-16 h-16 rounded-full ring-2 ring-white/30 shadow-md bg-base-300 overflow-hidden">
                <img v-if="character.photo" :src="character.photo" :alt="character.name"
                    class="object-cover w-full h-full" />
                <div v-else class="w-full h-full flex items-center justify-center">
                    <span class="text-2xl font-black text-primary">
                        {{ character.name?.charAt(0)?.toUpperCase() || '?' }}
                    </span>
                </div>
            </div>
            <!-- Online dot -->
            <span class="absolute bottom-0 right-0 flex h-3.5 w-3.5">
                <span v-if="isTyping"
                    class="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-400 opacity-75"></span>
                <span class="relative inline-flex rounded-full h-3.5 w-3.5 border-2 border-black/50"
                    :class="isTyping ? 'bg-amber-400' : 'bg-success'"></span>
            </span>
        </div>
        <div class="flex flex-col min-w-0">
            <div class="flex items-center gap-2">
                <span class="text-white font-bold text-xl leading-tight truncate">{{ character.name }}</span>
                <slot name="name-badge"></slot>
            </div>
            <span class="text-xs text-white/50 mt-0.5">
                <span v-if="isTyping" class="text-amber-400 animate-pulse font-bold">typing...</span>
                <span v-else>Online</span>
            </span>
        </div>
    </div>
</template>

<style scoped></style>

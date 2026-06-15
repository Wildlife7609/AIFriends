<script setup>
const props = defineProps({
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
    <div class="relative flex flex-col items-center">
        <!-- Background glow -->
        <div class="absolute inset-0 rounded-full blur-2xl opacity-30 scale-110 pointer-events-none"
            :style="{ background: 'radial-gradient(circle, hsl(var(--p)), transparent 70%)' }">
        </div>

        <!-- Avatar ring + photo -->
        <div class="relative">
            <div class="avatar">
                <div
                    class="w-24 h-24 rounded-full ring-4 ring-primary/50 ring-offset-2 ring-offset-base-100 shadow-2xl overflow-hidden bg-base-300">
                    <img v-if="character.photo" :src="character.photo" :alt="character.name"
                        class="object-cover w-full h-full" />
                    <div v-else class="w-full h-full flex items-center justify-center bg-gradient-to-br from-primary/40 to-secondary/40">
                        <span class="text-3xl font-black text-primary">
                            {{ character.name?.charAt(0)?.toUpperCase() || '?' }}
                        </span>
                    </div>
                </div>
            </div>

            <!-- Online / typing indicator -->
            <span class="absolute bottom-1 right-1 flex h-4 w-4">
                <span v-if="isTyping"
                    class="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75"></span>
                <span class="relative inline-flex rounded-full h-4 w-4 border-2 border-base-100"
                    :class="isTyping ? 'bg-primary' : 'bg-success'"></span>
            </span>
        </div>

        <!-- Name & status -->
        <div class="mt-3 text-center">
            <h2 class="text-lg font-extrabold text-base-content tracking-tight">{{ character.name }}</h2>
            <p class="text-xs text-base-content/50 mt-0.5">
                <span v-if="isTyping" class="text-primary animate-pulse">typing...</span>
                <span v-else>Online</span>
            </p>
        </div>
    </div>
</template>

<style scoped></style>

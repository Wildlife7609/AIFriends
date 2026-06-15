<script setup>
const props = defineProps({
    character: {
        type: Object,
        required: true
    },
    isTyping: {
        type: Boolean,
        default: false
    },
    compact: {
        type: Boolean,
        default: false
    }
})
</script>

<template>
    <!-- Compact mode: horizontal strip for modal header -->
    <div v-if="compact" class="flex items-center gap-3 flex-1 min-w-0">
        <div class="avatar shrink-0 relative">
            <div class="w-10 h-10 rounded-full ring-2 ring-white/30 shadow-lg bg-base-300 overflow-hidden">
                <img v-if="character.photo" :src="character.photo" :alt="character.name" class="object-cover w-full h-full" />
                <div v-else class="w-full h-full flex items-center justify-center">
                    <span class="text-lg font-black text-primary">
                        {{ character.name?.charAt(0)?.toUpperCase() || '?' }}
                    </span>
                </div>
            </div>
            <!-- Online dot -->
            <span class="absolute bottom-0 right-0 flex h-3 w-3">
                <span v-if="isTyping" class="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75"></span>
                <span class="relative inline-flex rounded-full h-3 w-3 border-2 border-black/50"
                    :class="isTyping ? 'bg-primary' : 'bg-success'"></span>
            </span>
        </div>
        <div class="flex flex-col min-w-0">
            <span class="text-white font-bold text-base leading-tight truncate">{{ character.name }}</span>
            <span class="text-xs text-white/50 mt-0.5">
                <span v-if="isTyping" class="text-primary/90 animate-pulse">typing...</span>
                <span v-else>Online</span>
            </span>
        </div>
    </div>

    <!-- Full mode: centered large avatar (for standalone display) -->
    <div v-else class="relative flex flex-col items-center">
        <!-- Background glow -->
        <div class="absolute inset-0 rounded-full blur-2xl opacity-30 scale-110 pointer-events-none"
            :style="{ background: 'radial-gradient(circle, hsl(var(--p)), transparent 70%)' }">
        </div>

        <!-- Avatar ring + photo -->
        <div class="relative">
            <div class="avatar">
                <div class="w-24 h-24 rounded-full ring-4 ring-primary/50 ring-offset-2 ring-offset-base-100 shadow-2xl overflow-hidden bg-base-300">
                    <img v-if="character.photo" :src="character.photo" :alt="character.name" class="object-cover w-full h-full" />
                    <div v-else class="w-full h-full flex items-center justify-center bg-gradient-to-br from-primary/40 to-secondary/40">
                        <span class="text-3xl font-black text-primary">
                            {{ character.name?.charAt(0)?.toUpperCase() || '?' }}
                        </span>
                    </div>
                </div>
            </div>

            <!-- Online / typing indicator -->
            <span class="absolute bottom-1 right-1 flex h-4 w-4">
                <span v-if="isTyping" class="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75"></span>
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

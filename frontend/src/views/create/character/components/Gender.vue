<script setup>
const modelValue = defineModel()

// Ensure a default fallback is set if not provided
if (!modelValue.value) {
    modelValue.value = 'female'
}
</script>

<template>
    <div class="form-control w-full">
        <label class="label mb-2">
            <span class="label-text font-bold">Gender</span>
            <span class="label-text-alt text-base-content/60">Required</span>
        </label>
        <div class="flex flex-col sm:flex-row gap-3">
            <!-- Female Option -->
            <label 
                class="label cursor-pointer gap-3 bg-base-200/40 hover:bg-base-200/80 px-4 py-3 rounded-xl border border-base-300/60 flex-1 justify-center transition-all duration-200 shadow-sm"
                :class="{ 'border-primary bg-primary/5 text-primary': modelValue === 'female' }"
            >
                <input 
                    type="radio" 
                    v-model="modelValue" 
                    value="female" 
                    class="radio radio-primary radio-sm" 
                />
                <span class="label-text font-semibold text-base-content/90" :class="{ 'text-primary': modelValue === 'female' }">
                    Female ♀️
                </span>
            </label>

            <!-- Male Option -->
            <label 
                class="label cursor-pointer gap-3 bg-base-200/40 hover:bg-base-200/80 px-4 py-3 rounded-xl border border-base-300/60 flex-1 justify-center transition-all duration-200 shadow-sm"
                :class="{ 'border-primary bg-primary/5 text-primary': modelValue === 'male' }"
            >
                <input 
                    type="radio" 
                    v-model="modelValue" 
                    value="male" 
                    class="radio radio-primary radio-sm" 
                />
                <span class="label-text font-semibold text-base-content/90" :class="{ 'text-primary': modelValue === 'male' }">
                    Male ♂️
                </span>
            </label>

            <!-- Other Option -->
            <label 
                class="label cursor-pointer gap-3 bg-base-200/40 hover:bg-base-200/80 px-4 py-3 rounded-xl border border-base-300/60 flex-1 justify-center transition-all duration-200 shadow-sm"
                :class="{ 'border-primary bg-primary/5 text-primary': modelValue === 'other' }"
            >
                <input 
                    type="radio" 
                    v-model="modelValue" 
                    value="other" 
                    class="radio radio-primary radio-sm" 
                />
                <span class="label-text font-semibold text-base-content/90" :class="{ 'text-primary': modelValue === 'other' }">
                    Other ⚧️
                </span>
            </label>
        </div>
    </div>
</template>

<style scoped></style>

<script setup>
import { IdCard, ImageIcon, Settings2, UserRound } from '@lucide/vue'
import { useTemplateRef } from 'vue'

import Photo from '@/components/photo/Photo.vue'
import BackgroundImage from './BackgroundImage.vue'
import Name from './Name.vue'
import Profile from './Profile.vue'
import Prompt from './Prompt.vue'
import Greeting from './Greeting.vue'
import Tags from './Tags.vue'
import VoiceId from './VoiceId.vue'
import TtsPreset from './TtsPreset.vue'
import IsPublic from './IsPublic.vue'
import Lore from './Lore.vue'
import Gender from './Gender.vue'
import ImagePrompt from './ImagePrompt.vue'

const character = defineModel({ type: Object, required: true })

defineProps({
    title: { type: String, required: true },
    subtitle: { type: String, required: true },
    submitLabel: { type: String, required: true },
    isSubmitting: { type: Boolean, default: false },
    initialPhoto: { type: String, default: null },
    initialBackground: { type: String, default: null },
    initialPreviewUrl: { type: String, default: null },
    loreStatus: { type: String, default: 'pending' },
    loreError: { type: String, default: '' },
    fieldErrors: { type: Object, default: () => ({}) },
    formError: { type: String, default: '' },
})

const emit = defineEmits(['submit', 'cancel', 'clearField'])

const photoRef = useTemplateRef('photoRef')
const bgRef = useTemplateRef('bgRef')
const imagePromptRef = useTemplateRef('imagePromptRef')

const handleSubmit = () => {
    emit('submit', {
        photoFile: photoRef.value?.getUploadFile() ?? null,
        bgFile: bgRef.value?.getUploadFile() ?? null,
        previewFile: imagePromptRef.value?.getPreviewFile() ?? null,
    })
}
</script>

<template>
    <div class="card bg-base-100 shadow-2xl w-full max-w-5xl border border-base-200/60 mt-4 sm:mt-8">
        <div class="card-body p-6 sm:p-10">
            <div class="border-b border-base-200 pb-4 mb-8">
                <h2
                    class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                    {{ title }}
                </h2>
                <p class="text-base-content/60 mt-1">{{ subtitle }}</p>
            </div>

            <div class="flex flex-col gap-8">
                <!-- Row 1: Avatar (1/3) & Identity Details (2/3) -->
                <div class="flex flex-col lg:flex-row gap-8 items-start">
                    <!-- Avatar Column (1/3) -->
                    <div class="w-full lg:w-1/3 flex flex-col gap-4 items-center">
                        <h3
                            class="text-lg font-bold flex items-center gap-2 w-full justify-center lg:justify-start">
                            <UserRound class="h-6 w-6 text-primary" />
                            Avatar Photo <span class="text-error">*</span>
                        </h3>
                        <Photo ref="photoRef" :photo="initialPhoto" :error="fieldErrors.photo"
                            @update-photo-file="emit('clearField', 'photo')"></Photo>
                    </div>
                    <!-- Identity Details Column (2/3) -->
                    <div class="w-full lg:w-2/3 flex flex-col gap-4">
                        <h3 class="text-lg font-bold flex items-center gap-2">
                            <IdCard class="h-6 w-6 text-primary" />
                            Identity & Personality
                        </h3>
                        <Name v-model="character.name" :error="fieldErrors.name"></Name>
                        <Gender v-model="character.gender"></Gender>
                        <Profile v-model="character.profile" :error="fieldErrors.profile"></Profile>
                    </div>
                </div>

                <!-- Divider -->
                <div class="border-t border-base-200 my-2"></div>

                <!-- Row 2: Cover Visual (1/3) & Configuration Details (2/3) -->
                <div class="flex flex-col lg:flex-row gap-8 items-start">
                    <!-- Cover Visual Column (1/3) -->
                    <div class="w-full lg:w-1/3 flex flex-col gap-4 items-stretch">
                        <h3 class="text-lg font-bold flex items-center gap-2">
                            <ImageIcon class="h-6 w-6 text-primary" />
                            Background Image <span class="text-error">*</span>
                        </h3>
                        <BackgroundImage ref="bgRef" :image="initialBackground" :error="fieldErrors.background_image"
                            class="min-h-[525px] max-h-[525px]"
                            @update-background-file="emit('clearField', 'background_image')"></BackgroundImage>
                    </div>
                    <!-- Configuration Details Column (2/3) -->
                    <div class="w-full lg:w-2/3 flex flex-col gap-4">
                        <h3 class="text-lg font-bold flex items-center gap-2">
                            <Settings2 class="h-6 w-6 text-primary" />
                            Advanced Configuration
                        </h3>
                        <div
                            class="bg-base-200/40 rounded-box p-6 flex flex-col gap-5 border border-base-200 flex-1">
                            <Prompt v-model="character.prompt"></Prompt>
                            <ImagePrompt ref="imagePromptRef" v-model="character.image_prompt"
                                :initialPreviewUrl="initialPreviewUrl"
                                @use-as-avatar="(url) => photoRef?.setPhotoFromBase64(url)"
                                @use-as-background="(url) => bgRef?.setBackgroundFromBase64(url)"></ImagePrompt>
                            <Greeting v-model="character.greeting"></Greeting>
                            <div class="flex flex-col sm:flex-row gap-5">
                                <Tags v-model="character.tags" class="flex-1"></Tags>
                                <VoiceId v-model="character.voice_id" :ttsPreset="character.tts_preset"
                                    :greeting="character.greeting" class="flex-1"></VoiceId>
                            </div>
                            <IsPublic v-model="character.is_public"></IsPublic>
                            <TtsPreset v-model="character.tts_preset"></TtsPreset>
                        </div>
                    </div>
                </div>

                <!-- Divider -->
                <div class="border-t border-base-200 my-2"></div>

                <!-- Row 3: Character Lore (Full Width) -->
                <div class="w-full">
                    <Lore v-model="character.lore_text" :status="loreStatus" :error="loreError"
                        :field-error="fieldErrors.lore_text" @retry="handleSubmit"></Lore>
                </div>

                <!-- Form-level error -->
                <p v-if="formError" role="alert" class="text-sm text-error text-right -mb-2">{{ formError }}</p>

                <!-- Actions -->
                <div class="card-actions justify-end mt-6 pt-6 border-t border-base-200">
                    <button type="button" @click="emit('cancel')"
                        class="btn btn-ghost hover:bg-base-200 transition-transform">Cancel</button>
                    <button type="button" @click="handleSubmit" :disabled="isSubmitting"
                        class="btn btn-primary px-8">
                        <span v-if="isSubmitting" class="loading loading-spinner loading-sm"></span>
                        {{ submitLabel }}
                    </button>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped></style>

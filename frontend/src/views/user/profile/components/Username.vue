<script setup>
const username = defineModel({ default: '' })
</script>

<template>
    <fieldset class="fieldset p-0">
        <legend class="fieldset-legend font-semibold text-base-content/80">Username</legend>
        <input v-model="username" type="text" autocomplete="username" placeholder="Enter your username"
            class="input input-bordered input-primary w-full" />
    </fieldset>
</template>

<style scoped></style>
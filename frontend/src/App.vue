<script setup>
import PalaceEntry from './components/PalaceEntry.vue'
</script>
<template>
  <router-view v-slot="{ Component, route }">
    <PalaceEntry v-if="route.name === 'Login' || route.name === 'Register'" :register="route.name === 'Register'">
      <component :is="Component" :key="route.name" />
    </PalaceEntry>
    <component v-else :is="Component" />
  </router-view>
</template>

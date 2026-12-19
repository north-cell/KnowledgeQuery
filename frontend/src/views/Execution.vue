<script setup>
import {useRoute,useRouter} from 'vue-router'
import ExecutionDrawer from '../components/chat/ExecutionDrawer.vue'

const route = useRoute()
const router = useRouter()
function close(sid) {
  router.replace({path:'/chat',query:sid ? {sid} : {}})
}
</script>

<template>
  <ExecutionDrawer :key="route.params.rid" :rid="route.params.rid" standalone @close="close"/>
</template>

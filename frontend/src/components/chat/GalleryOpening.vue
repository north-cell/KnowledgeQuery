<script setup>
import {TopRight} from '@element-plus/icons-vue'
defineProps({mode:Number})
defineEmits(['ask'])
const titles = [[],['今日，','探寻何物？'],['翻阅馆藏，','查找答案'],['文物','有何关联？'],['从一件','藏品开始']]
const samples = [
  [],
  [['建筑','故宫的屋顶为什么多用黄色琉璃瓦？'],['器物','青铜器上的饕餮纹有什么寓意？'],['丹青','《千里江山图》用了哪些颜料？']],
  [['器物','中国古代青铜器有哪些特点？'],['历史','兵马俑是怎样被发现的？'],['交流','丝绸之路上流传过哪些工艺？']],
  [['时代','商代有哪些代表性的青铜器？'],['馆藏','大英博物馆收藏了哪些中国瓷器？'],['工艺','哪些文物使用了掐丝珐琅工艺？']],
  [['馆藏','司母戊鼎有多重？'],['工艺','后母戊青铜方鼎是怎样铸造的？'],['场馆','中国国家博物馆在哪里？']]
]
</script>
<template>
  <section class="opening">
    <div class="art">
      <small>{{ mode===4 ? '中国国家博物馆' : '博物馆知识问答' }}</small>
      <h2>{{ titles[mode][0] }}<br />{{ titles[mode][1] }}</h2>
    </div>
    <slot />
    <div class="examples">
      <button v-for="[tag,question] in samples[mode]" :key="tag" @click="$emit('ask',question)">
        <span>{{tag}}</span>{{question}}<el-icon><TopRight/></el-icon>
      </button>
    </div>
  </section>
</template>
<style scoped>
.opening {width:100%;animation:unfold .55s ease-out}
@keyframes unfold {from {opacity:0;transform:translateY(8px)}}
.art {position:relative;isolation:isolate;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;min-height:clamp(180px,29vh,295px);margin:0 0 18px}
.art:before {content:"";position:absolute;inset:0 0 0 24%;z-index:-1;background:url('/palace.webp') 62% 57% / cover;mask-image:linear-gradient(90deg,transparent 14%,#0002 34%,#000 72%),linear-gradient(transparent,#000 15%,#000 82%,transparent);mask-composite:intersect}
small {display:flex;gap:12px;align-items:center;letter-spacing:3px;font-size:13px;color:var(--cinnabar)}
small:before {content:"";width:34px;height:1px;background:#b28a53}
br {display:none}
h2 {max-width:60%;text-wrap:balance;font:600 clamp(30px,3.2vw,44px)/1.45 var(--song);margin:16px 0;color:#3b2c23;letter-spacing:2px;text-shadow:0 1px 10px #fff6dd}
.examples {margin-top:24px}
button {width:100%;display:flex;align-items:center;gap:15px;border:none;border-bottom:1px solid #dac9ad80;color:#51443a;cursor:pointer;text-align:left;background:transparent;padding:16px 4px;font:inherit;font-size:15px}
span {color:var(--cinnabar);white-space:nowrap;font:600 15px var(--song);letter-spacing:3px;border-right:1px solid #d5b98e;padding-right:15px}
.el-icon {margin-left:auto;color:#9f8058;transition:transform .25s}
button:hover {color:var(--cinnabar)}
button:hover .el-icon {transform:translate(2px,-2px)}
@media(max-width:700px){br{display:block}.art {min-height:175px}.art:before{inset:0 -16px 0 20%;opacity:.65}h2{max-width:58%;font-size:clamp(22px,6.7vw,28px);letter-spacing:1px}button{font-size:14px;gap:10px}span{padding-right:10px}}
</style>

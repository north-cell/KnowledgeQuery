<script setup>
import {TopRight} from '@element-plus/icons-vue'
defineProps({mode:Number})
defineEmits(['ask','photo'])
const titles = {
  1:['今日，','探寻何物？'], 2:['翻阅馆藏，','查找答案'], 3:['文物','有何关联？'],
  4:['文档问答',''], 5:['宫阙问知 · ','智能文博问答'],
}
const scopes = {
  1:'文博科普问答 · 馆藏精准检索请新建问知对话',
  2:'当前公共库收录：中国国家博物馆 923 节馆藏与参观资料（暂未收录故宫等其他馆藏）',
  3:'当前图谱收录：大英博物馆、普林斯顿大学艺术博物馆、哈佛艺术博物馆等海外藏中国文物',
  4:'归档只读',
  5:'自动匹配中国国家博物馆 923 节馆藏资料与海外三馆（大英 / 普林斯顿 / 哈佛）文物图谱。支持拍照或上传展品、展签照片核验馆藏。',
}
const samples = {
  1:[
    ['建筑','故宫太和殿为什么采用重檐庑殿顶？'],
    ['工艺','古代青铜器的块范铸造法是怎样的？'],
    ['陶瓷','宋代汝窑瓷器的釉色有什么特点？'],
    ['丹青','《千里江山图》有哪些青绿山水画的特点？'],
    ['壁画','敦煌莫高窟壁画常用哪些颜料？'],
    ['礼制','良渚文化的玉琮有什么用途？'],
  ],
  2:[
    ['凤冠','孝端皇后九龙九凤冠是在哪里出土的？采用了哪些制作工艺？'],
    ['青铜','后母戊青铜方鼎有多重？鼎耳是怎样铸造的？'],
    ['铭文','利簋铭文记载了什么历史事件？'],
    ['彩陶','人面鱼纹彩陶盆的图案有什么特点？'],
    ['瓷器','青花云龙纹罐上绘有哪些纹饰？使用了什么青料？'],
    ['钱币','大明通行宝钞为什么逐渐退出流通？'],
  ],
  3:[
    ['大英','大英博物馆的青花瓷算盘架是什么年代的？'],
    ['大英','大英博物馆的青花缠枝牡丹纹碗有哪些纹饰？'],
    ['普林斯顿','普林斯顿大学艺术博物馆的清芬斋墨锭尺寸是多少？'],
    ['普林斯顿','普林斯顿大学艺术博物馆的《一枝茉莉》采用了什么绘画形式？'],
    ['哈佛','哈佛艺术博物馆的四蝉玉环属于什么年代，尺寸是多少？'],
    ['哈佛','哈佛艺术博物馆的直颈梅瓶来自哪个窑口？'],
  ],
  4:[],
  5:[
    ['国博','介绍一下中国国家博物馆的人面鱼纹彩陶盆'],
    ['海外','大英博物馆收藏了哪些清代瓷器或特色文物？'],
    ['跨馆','有哪些著名的唐代青铜器或陶瓷藏品？'],
    ['工艺','中国古代青铜器常用的“块范法”是什么工艺？'],
  ],
}
</script>
<template>
  <section class="opening" :class="{smart:mode===5}">
    <div class="art">
      <small v-if="mode!==5">博物馆知识问答</small>
      <h2>{{ titles[mode][0] }}<br :class="{break:mode===5}" />{{ titles[mode][1] }}</h2>
    </div>
    <p class="scope">{{ scopes[mode] }}</p>
    <slot />
    <div v-if="samples[mode].length" class="examples">
      <button v-if="mode===5" class="photo-entry" @click="$emit('photo')">
        <span>拍照/传图识文物</span>上传展品或展签，先看画面再验馆藏<el-icon><TopRight/></el-icon>
      </button>
      <button v-for="[tag,question] in samples[mode]" :key="question" @click="$emit('ask',question)">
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
.scope {font:14px/1.65 var(--song);color:#735435;border-top:1px solid #d9bd91;padding:10px 0 14px;text-wrap:balance}
.examples {margin-top:24px}
.smart .photo-entry {border:1px solid #dec49f;background:#f8edd8;border-radius:24px;padding:9px 14px;color:#755331}
@media(max-width:520px){.scope{font-size:12px;text-wrap:wrap}.examples{margin-top:12px}}
button {width:100%;display:flex;align-items:center;gap:15px;border:none;border-bottom:1px solid #dac9ad80;color:#51443a;cursor:pointer;text-align:left;background:transparent;padding:16px 4px;font:inherit;font-size:15px}
span {color:var(--cinnabar);white-space:nowrap;font:600 15px var(--song);letter-spacing:3px;border-right:1px solid #d5b98e;padding-right:15px}
.el-icon {margin-left:auto;color:#9f8058;transition:transform .25s}
button:hover {color:var(--cinnabar)}
button:hover .el-icon {transform:translate(2px,-2px)}
@media(max-width:700px){br{display:block}.art {min-height:175px}.art:before{inset:0 0 0 20%;opacity:.65}h2{max-width:58%;font-size:clamp(22px,6.7vw,28px);letter-spacing:1px}button{font-size:14px;gap:10px}span{padding-right:10px}}
.break {display:block}
.smart .art {min-height:clamp(150px,24vh,240px);margin-bottom:10px}
.smart h2 {margin:0}
@media(max-width:520px){
  .smart .art {min-height:82px;margin-bottom:4px}
  .smart .scope {margin:0;padding:7px 0}
  .smart .examples {margin-top:8px}
  button {min-height:44px}
  .smart button {font-size:13px;line-height:1.45;gap:7px;padding:8px 0}
  .smart .photo-entry {padding-inline:14px}
  .smart span {font-size:13px;letter-spacing:1px;padding-right:7px}
  .smart .el-icon {flex:none}
}
</style>

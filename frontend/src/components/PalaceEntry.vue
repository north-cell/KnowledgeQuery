<script setup>
import PalaceMark from './PalaceMark.vue'
defineProps({ register: Boolean })
</script>

<template>
  <main class="entry" :class="{ registering: register }">
    <section class="painting" aria-label="宫阙问知">
      <img class="scene" src="/palace.webp" fetchpriority="high" alt="朱墙金瓦的故宫角楼，白鹤掠过松枝与落日" />
      <div class="brand"><PalaceMark /><div>宫阙问知<small>博物馆知识问答系统</small></div></div>
      <div class="inscription" aria-hidden="true">紫禁城<span></span>角楼暮色</div>
      <div class="gates" aria-hidden="true"><i></i><i></i></div>
    </section>
    <section class="paper">
      <div class="frame" aria-hidden="true"><i v-for="n in 4" :key="n"></i></div>
      <Transition :name="register ? 'forward' : 'back'" mode="out-in">
        <div :key="register" class="folio" :class="{signup:register}">
          <svg class="crest" viewBox="0 0 260 54" aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
            <path d="M1 38H69m122 0h68M11 42h46m146 0h46M70 38l4-4 4 4-4 4zM182 38l4-4 4 4-4 4z"/>
            <g stroke-width="1.45">
              <path d="M130 4v5m-18-2c1 5 35 5 36 0m-31 3c-5 6-13 11-24 11l6 4h62l6-4c-11 0-19-5-24-11M95 21h70M106 25c-3 5-12 9-21 8l7 5h76l7-5c-9 1-18-3-21-8M88 34h84M94 48h72m-76 3h80"/>
              <path d="M101 38v10m9-10v10m10-10v10m20-10v10m10-10v10m9-10v10m-34 0v-7h10v7m-5-7v7"/>
            </g>
          </svg>
          <slot />
        </div>
      </Transition>
    </section>
  </main>
</template>

<style>
.entry {
  display:grid; grid-template-columns:55% 1fr; min-height:100dvh;
  background:#fbf7ef; --gold:#ae7938;
}
.painting { position:sticky; top:0; height:100dvh; overflow:hidden; background:#ead1aa; }
.scene { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; object-position:48% 48%;
  transition:transform 1.25s cubic-bezier(.22,.72,.25,1); transform-origin:72% 45%; }
.registering .scene { transform:scale(1.13) }
.brand { position:absolute; top:6%; left:7%; display:flex; align-items:center; gap:16px; color:#402213;
  font: 34px/1.15 var(--song); letter-spacing:.17em; animation:rise .8s .55s both; }
.brand img { width:56px; height:56px }
.brand small { display:block; font:13px/1.3 var(--song); letter-spacing:.37em; margin-top:7px }
.inscription { position:absolute; bottom:5%; right:6%; font:15px var(--song); color:#ffefcd; letter-spacing:.25em; display:flex; align-items:center; gap:14px }
.inscription span { width:38px; height:1px; background:currentColor }
.gates { position:absolute; inset:0; display:flex; pointer-events:none; }
.gates i { position:relative; width:50%; background:
  radial-gradient(circle,#f5d089 0%,#ab7229 8%,#662215 10%,transparent 12%) center / 20% 14%,
  linear-gradient(90deg,#711d16,#a83425 18%,#912319 92%,#671a14);
  box-shadow:inset 0 0 0 7px #792118, inset 0 0 0 9px #b36d36;
  animation:open-gate 1.1s cubic-bezier(.72,0,.18,1) both; }
.gates i::before { content:''; position:absolute; top:48%; right:5%; width:11%; aspect-ratio:1; border:6px solid #c39246; border-radius:50%; box-shadow:0 4px 4px #43150688 }
.gates i + i { scale:-1 1 }
@keyframes open-gate { to { transform:translateX(-102%) } }
@keyframes rise { from { opacity:0; transform:translateY(14px) } }
.paper { position:relative; display:grid; place-items:center; padding:76px 13%; min-width:0;
  background:radial-gradient(ellipse at 55% 42%,#fffdf8,#faf5eb 80%,#f4ead9); }
.frame { position:absolute; inset:24px; border:1px solid #b38c4b52; pointer-events:none }
.frame i { width:29px; height:29px; position:absolute; border:solid #b88e53; border-width:2px 0 0 2px; top:-1px; left:-1px }
.frame i::before,.frame i::after { content:''; position:absolute; inset:4px; border:1px solid #b88e53; border-right:0; border-bottom:0 }
.frame i::after { inset:-2px auto auto -2px; width:12px; height:12px; border:2px solid #b88e53 }
.frame i:nth-child(2){left:auto;right:-1px;transform:rotate(90deg)}
.frame i:nth-child(3){top:auto;bottom:-1px;transform:rotate(-90deg)}
.frame i:nth-child(4){inset:auto -1px -1px auto;transform:rotate(180deg)}
.folio { width:100%; max-width:390px }
.paper { animation:rise .65s both }
.crest { display:block; width:212px; margin:0 auto 19px; color:var(--gold) }
.entry h1 { font: 34px/1.45 var(--song); letter-spacing:.17em; text-indent:.17em; text-align:center; margin-bottom:35px }
.entry .el-form-item { margin-bottom:24px }
.entry .el-form-item__label { font-size:14px; letter-spacing:.09em; color:#473830; margin-bottom:8px }
.entry .el-input__wrapper { border-radius:5px; min-height:50px; padding:0 16px; background:#fffdf9; box-shadow:0 0 0 1px #d8c9b4 inset }
.entry .el-input__wrapper.is-focus { box-shadow:0 0 0 1px var(--cinnabar) inset,0 0 0 4px #942e250a }
.entry .el-input__prefix { font-size:18px; color:#936e47 }
.entry .el-input__inner { font-size:15px; --el-input-placeholder-color:#998f83 }
.entry .el-checkbox { --el-checkbox-text-color:#675b50; --el-checkbox-input-border:1px solid #bfb09d; }
.entry .action { width:100%; min-height:52px; border-radius:5px; font:19px var(--song); letter-spacing:.5em; text-indent:.5em;
  background:linear-gradient(105deg,#922b22,#ac392b,#922b22); border:1px solid #88281c;
  box-shadow:inset 0 0 0 3px #9c3025,inset 0 0 0 4px #edc18c70,0 6px 15px #7b200e14; transition:transform .25s,filter .25s }
.entry .action:hover { transform:translateY(-2px); filter:brightness(1.08) }
.entry .options { margin:-10px 0 22px; display:flex; gap:5px; align-items:center; font-size:14px; flex-wrap:wrap; }
.entry .guest-entry {display:block;margin-top:13px;padding:9px 6px;border:1px solid #d5b88b;border-radius:5px;text-align:center;font:16px/1.5 var(--song);background:#fffaf0}
.entry .guest-entry:hover {background:#f6ebd9;text-decoration:none}
.entry .switch { text-align:center; margin-top:18px; color:#716257; font-size:14px }
.entry .switch a { margin-left:10px; font-weight:600 }
.entry .switch a::after { content:'→'; margin-left:6px; display:inline-block; transition:transform .25s }
.entry .switch a:hover::after { transform:translateX(5px) }
.signup .crest { width:165px; margin-bottom:9px }
.signup h1 { margin-bottom:21px; font-size:30px }
.signup .el-form-item { margin-bottom:20px }
.signup .el-input__wrapper { min-height:44px }
.signup .options { margin:0 0 16px; gap:0 }
.signup .switch { margin-top:18px }
.forward-enter-active,.back-enter-active { transition:opacity .35s,transform .42s ease-out }
.forward-leave-active,.back-leave-active { transition:opacity .2s,transform .2s }
.forward-enter-from,.back-leave-to { opacity:0; transform:translateX(24px) }
.back-enter-from,.forward-leave-to { opacity:0; transform:translateX(-24px) }
@media(max-width:980px){
  .entry { grid-template-columns:48% 1fr }
  .paper { padding:60px 10% }
  .brand { font-size:28px; gap:12px }
  .scene { object-position:28% center }
  .painting::after { content:''; position:absolute; inset:0; pointer-events:none; background:radial-gradient(ellipse 87% 22% at 18% 7%,#f4d5a7e6,transparent); }
  .brand,.inscription { z-index:1 }
  .gates { z-index:2 }
  .brand img { width:48px; height:48px }
  .brand small { font-size:11px }
}
@media(max-width:740px){
  .entry { display:block }
  .painting { position:relative; height:clamp(170px,29svh,290px) }
  .scene { object-position:50% 39% }
  .painting::after { background:radial-gradient(ellipse 64% 55% at 18% 20%,#f7d9a9 0%,#f4d5a7bb 45%,transparent) }
  .brand { top:12%; left:5%; font-size:22px; gap:9px }
  .brand small { letter-spacing:.28em }
  .brand img { width:40px; height:40px }
  .brand small { font-size:10px; margin-top:4px }
  .inscription { display:none }
  .paper { padding:38px max(32px,9%); min-height:71svh }
  .frame { inset:14px }
  .crest { width:150px; margin-bottom:10px }
  .entry h1 { font-size:27px; margin-bottom:23px }
  .entry .el-input__wrapper { min-height:46px }
  .entry .el-input__inner { font-size:16px }
  .entry .switch { margin-top:20px }
  .entry .options,.entry .el-checkbox__label { font-size:13px }
}
@media(max-width:520px) and (max-height:740px){
  .painting {height:21svh}
  .paper {padding:26px 32px;min-height:79svh}
  .crest {width:120px;margin-bottom:6px}
  .entry h1 {font-size:24px;margin-bottom:12px}
  .entry .el-form-item {margin-bottom:18px}
  .entry .el-form-item__label {margin-bottom:4px}
  .entry .options {margin-bottom:12px}
  .entry .switch {margin-top:10px}
}
</style>

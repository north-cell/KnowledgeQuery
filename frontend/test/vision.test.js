import test from 'node:test'
import assert from 'node:assert/strict'
import {canSend, compressImage, withPhoto} from '../src/utils/imageCompress.js'
import {recordStep, restoreUsage, recentHistory} from '../src/services/routing.js'
import {describe, stage} from '../src/services/stages.js'
import {lightweight} from '../src/stores/guestSummary.js'

test('reject unsupported or oversized photos before decode', async () => {
  await assert.rejects(compressImage({type:'image/svg+xml'}), /JPG/)
  await assert.rejects(compressImage({type:'image/png',size:15*1024*1024+1}), /15MB/)
})

test('EXIF decode fallback, scaled paper backing, JPEG quality ladder and bitmap release', async t => {
  const attempts = []
  const bitmap = {width:4000,height:3000,close:t.mock.fn()}
  const decode = t.mock.fn(async (_, opts) => {
    if (opts) throw new TypeError()
    return bitmap
  })
  const context = {fillRect(){},drawImage(){}}
  const canvas = {
    getContext:()=>context,
    toBlob(callback,type,quality) {
      attempts.push([this.width,this.height,type,quality])
      callback({size:attempts.length < 4 ? 3*1024*1024 : 1024})
    },
  }
  globalThis.createImageBitmap = decode
  globalThis.document = {createElement:()=>canvas}
  t.after(()=>{ delete globalThis.document; delete globalThis.createImageBitmap })
  const image = await compressImage({type:'image/webp',size:6000000})
  assert.equal(image.size, 1024)
  assert.equal(decode.mock.calls[0].arguments[1].imageOrientation, 'from-image')
  assert.equal(context.fillStyle,'#faf6ec')
  assert.deepEqual(attempts, [
    [1600,1200,'image/jpeg',0.85], [1600,1200,'image/jpeg',0.72],
    [1600,1200,'image/jpeg',0.58], [1200,900,'image/jpeg',0.58],
  ])
  assert.equal(bitmap.close.mock.callCount(), 1)
})

test('ChatComposer allows a photo alone, keeps plain JSON and sends one image part', () => {
  const blob = new Blob(['photo'], {type:'image/jpeg'})
  assert.equal(canSend(' ', null, false), false)
  assert.equal(canSend(' ', blob, true), false)
  assert.equal(canSend('', blob, false), true)
  const payload = {content:'鼎',source_mode:'public_kb'}
  assert.equal(withPhoto(payload,null),payload)
  const form = withPhoto(payload,blob)
  assert.deepEqual(JSON.parse(form.get('payload')),payload)
  assert.equal(form.get('image').size,blob.size)
})

test('vision stages, archived clues and guest history survive without photo data', () => {
  assert.equal(stage('tool.started',{name:'vlm.analyze'}),'正在识别文物图像')
  assert.match(stage('vision.analyzed'),/图像/)
  assert.match(describe({type:'run.failed',payload:{error_code:'vision_timeout'}}),/超时/)
  const live = {}, restored = {}, vision = {summary:'后母戊鼎'}
  recordStep(live,{type:'vision.analyzed',payload:vision})
  restoreUsage(restored,{vision})
  assert.deepEqual(live.visionInfo, restored.visionInfo)
  const user = {type:'user',content:'识别',hasImage:true,localImageUrl:'blob:abc',
    localPhoto:'data:image/png;base64,abc',visionSummary:'后母戊鼎'+'商'.repeat(140)}
  const records = lightweight([{messages:[user, {...user,visionSummary:user.localPhoto}]}])
  assert.doesNotMatch(JSON.stringify(records),/base64|blob:|localPhoto|localImageUrl/)
  const first = records[0].messages[0]
  assert.equal(first.hasImage,true)
  assert.equal(first.visionSummary.length,120)
  assert.match(recentHistory([first])[0].content,/^\[用户上传文物图识别线索：后母戊鼎/)
  assert.equal(first.content,'识别')
})

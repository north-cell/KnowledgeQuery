const MB = 1024 * 1024

export async function compressImage(file) {
  if (!['image/jpeg','image/png','image/webp'].includes(file.type)) {
    throw new Error('仅支持 JPG、PNG、WebP 格式图片')
  }
  if (file.size > 15 * MB) throw new Error('图片过大，请选择 15MB 以内的照片')
  let bitmap
  try {
    try {
      bitmap = await createImageBitmap(file, {imageOrientation:'from-image'})
    } catch (error) {
      if (!(error instanceof TypeError)) throw error
      bitmap = await createImageBitmap(file)
    }
  } catch {
    throw new Error('无法读取照片，请换一张清晰的图片')
  }
  try {
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')
    for (const edge of [1600,1200]) {
      const ratio = Math.min(1, edge / Math.max(bitmap.width, bitmap.height))
      canvas.width = Math.max(1, Math.round(bitmap.width * ratio))
      canvas.height = Math.max(1, Math.round(bitmap.height * ratio))
      context.fillStyle = '#faf6ec'
      context.fillRect(0, 0, canvas.width, canvas.height)
      context.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
      for (const quality of edge === 1600 ? [0.85,0.72,0.58] : [0.58]) {
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', quality))
        if (!blob) throw new Error()
        if (blob.size <= 2 * MB) return blob
      }
    }
  } catch {
    throw new Error('照片压缩失败，请重新选择图片')
  } finally {
    bitmap.close()
  }
  throw new Error('照片压缩后仍超过 2MB，请选择较小的图片')
}

export function canSend(text, photo, compressing) {
  return !compressing && Boolean(text.trim() || photo)
}

export function withPhoto(payload, photo) {
  if (!photo) return payload
  const form = new FormData()
  form.append('payload', JSON.stringify(payload))
  form.append('image', photo, 'relic.jpg')
  return form
}

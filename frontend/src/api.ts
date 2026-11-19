export interface Envelope<T> {
  code: number
  message: string
  request_id: string
  data: T
  page: any
}

async function parse(res: Response): Promise<any> {
  let body: any = null
  try {
    body = await res.json()
  } catch {
    body = null
  }
  if (!res.ok || !body || body.code !== 0) {
    const msg = body?.message || `HTTP ${res.status} ${res.statusText}`
    throw new Error(msg)
  }
  return body.data
}

export async function get<T = any>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json" } })
  return parse(res)
}

export async function post<T = any>(path: string, payload: any = {}): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(payload),
  })
  return parse(res)
}

export async function uploadAsset(equipmentId: string, file: File, title?: string): Promise<any> {
  const fd = new FormData()
  fd.append("equipment_id", equipmentId)
  fd.append("file", file)
  if (title) fd.append("title", title)
  const res = await fetch("/api/v1/assets/upload", { method: "POST", body: fd })
  return parse(res)
}

export function fmtTime(iso?: string | null): string {
  if (!iso) return "—"
  return iso.replace("T", " ").slice(0, 19)
}

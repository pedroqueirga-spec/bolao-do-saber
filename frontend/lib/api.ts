export class ApiError extends Error {
  status: number;
  code?: string;
  fields?: { campo: string; mensagem: string }[];
  constructor(message: string, status: number, code?: string, fields?: { campo: string; mensagem: string }[]) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

const GENERIC = "Não foi possível falar com o servidor. Verifique sua conexão e tente de novo.";

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  let res: Response;
  try {
    res = await fetch(path.startsWith("/") ? path : `/${path}`, {
      credentials: "include",
      cache: "no-store",
      ...rest,
      headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
  } catch {
    throw new ApiError(GENERIC, 0);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : GENERIC;
    const fields = Array.isArray(data?.erros) ? data.erros : undefined;
    const msg = fields?.length ? `${detail} ${fields.map((f: { mensagem: string }) => f.mensagem).join(" ")}` : detail;
    throw new ApiError(msg, res.status, data?.code, fields);
  }
  return data as T;
}

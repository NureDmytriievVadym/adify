const uuidPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const compactPattern = /^[A-Za-z0-9_-]{21}[AQgw]$/;

function compactUuid(id: string): string {
  if (!uuidPattern.test(id)) return id;
  const hex = id.replaceAll('-', '');
  const bytes = hex.match(/../g)!.map((pair) => Number.parseInt(pair, 16));
  return btoa(String.fromCharCode(...bytes))
    .replaceAll('+', '-')
    .replaceAll('/', '_')
    .replace(/=+$/, '');
}

export function recordUuid(id: string): string {
  if (!compactPattern.test(id)) return id;
  const bytes = atob(id.replaceAll('-', '+').replaceAll('_', '/') + '==');
  const hex = Array.from(bytes, (byte) => byte.charCodeAt(0).toString(16).padStart(2, '0')).join(
    '',
  );
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export const chatHref = (id: string) => `/chats/${encodeURIComponent(compactUuid(id))}`;
export const orderHref = (id: string) => `/orders/${encodeURIComponent(compactUuid(id))}`;

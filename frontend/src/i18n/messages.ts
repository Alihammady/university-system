// Message catalogs: the base catalog plus one file per feature area (messages/areas), so areas
// can be edited independently. Areas deep-merge into the base; scripts/check-i18n.mjs checks
// the merged result for en/ar parity.
export const AREAS = ["learning", "teaching", "platform"] as const;

type Tree = { [key: string]: string | Tree };

export function merge(target: Tree, source: Tree): Tree {
  for (const [key, value] of Object.entries(source)) {
    const current = target[key];
    target[key] =
      value && typeof value === "object" && current && typeof current === "object"
        ? merge({ ...current }, value)
        : value;
  }
  return target;
}

export async function loadMessages(locale: string): Promise<Tree> {
  const base = (await import(`../../messages/${locale}.json`)).default as Tree;
  let messages: Tree = { ...base };
  for (const area of AREAS) {
    const extra = (await import(`../../messages/areas/${area}.${locale}.json`)).default as Tree;
    messages = merge(messages, extra);
  }
  return messages;
}

// The cards of the server's page (DM-328, the owner's word 20.12: one page,
// a card a component): "Server", a card for each stack of the product, the
// brand. A key goes to the card of its own stack, as the passport and the
// version's `declared` name it -- no product's name in the code:
// `params.<stack>.*`, `services.<stack>.*` and a secret of `<stack>`; a domain -- by the stack
// `declared` gives it (the product's, or one `declared` does not name: Server);
// `product.ref` -- the product's; `packages.*` -- the brand; the rest -- Server.
// An option is the server's; one that switches a stack on is seen in that
// stack's card too -- the same field (`options`).

import { dotted, type DeclaredFact, type Field, type Secret, type Wanted } from './passport'

export const SERVER = 'server'
export const BRAND = 'brand'

// An option's stack (the dispatcher's Р2): every domain, secret and parameter
// the version reads under it is of one stack, not the product's -- that
// stack; else none (the option stays the server's alone).
export function optionStacks(
  fact: DeclaredFact | null,
  product: string | null,
): Map<string, string> {
  const found = new Map<string, string>()
  if (fact === null) return found
  const of = new Map<string, Set<string>>()
  for (const row of [...fact.domains, ...fact.asked, ...fact.params]) {
    if (row.when === null) continue
    const stacks = of.get(row.when) ?? new Set<string>()
    stacks.add(row.stack)
    of.set(row.when, stacks)
  }
  for (const [option, stacks] of of) {
    const [stack] = [...stacks]
    if (stacks.size === 1 && stack !== undefined && stack !== product) found.set(option, stack)
  }
  return found
}

function domainStack(fact: DeclaredFact | null, name: string): string | null {
  return fact?.domains.find((d) => d.name === name)?.stack ?? null
}

// The card of a field of the passport.
export function cardOfField(
  field: Field,
  fact: DeclaredFact | null,
  product: string | null,
): string {
  const [root, a] = field.path
  if (root === 'params' && field.path.length === 3 && a) return a
  // DM-326: a service's version the passport holds
  if (root === 'services' && a) return a
  if (root === 'packages') return BRAND
  if (dotted(field.path) === 'product.ref' && product !== null) return product
  if (root === 'domains' && a) {
    const stack = domainStack(fact, a)
    if (stack !== null && stack !== product) return stack
  }
  return SERVER
}

export function cardOfSecret(secret: Pick<Secret, 'stack'>): string {
  return secret.stack
}

// The card of a key the version declares and the passport lacks.
export function cardOfWanted(
  item: Wanted,
  fact: DeclaredFact | null,
  product: string | null,
): string {
  const [root, a = ''] = item.path
  if (root === 'params' || root === 'asked') return a
  if (root === 'domains') {
    const stack = domainStack(fact, a)
    return stack !== null && stack !== product ? stack : SERVER
  }
  return SERVER
}

// The stacks of the product with a card: the product, its services, and any
// other a key of the passport or of `declared` names (a stack not installed
// on the box -- its card says so). The product first, then the services in
// the box's order, then the rest by name.
export function stackCards(
  product: string | null,
  services: string[],
  fields: Field[],
  secrets: Pick<Secret, 'stack'>[],
  fact: DeclaredFact | null,
): string[] {
  const named = new Set<string>()
  for (const field of fields) {
    const card = cardOfField(field, fact, product)
    if (card !== SERVER && card !== BRAND) named.add(card)
  }
  for (const secret of secrets) named.add(cardOfSecret(secret))
  for (const row of [...(fact?.asked ?? []), ...(fact?.params ?? [])]) named.add(row.stack)
  const first = [...(product === null ? [] : [product]), ...services]
  const rest = [...named].filter((stack) => stack !== '' && !first.includes(stack)).sort()
  return [...first, ...rest]
}

// Firebase Auth (loaded only when the server runs AUTH_MODE=firebase or both).
// The web config comes from the server at runtime (/api/auth/config), so one build
// works for any Firebase project. These values are public identifiers, not secrets.
import { initializeApp, type FirebaseOptions } from 'firebase/app'
import {
  createUserWithEmailAndPassword,
  getAuth,
  GoogleAuthProvider,
  onIdTokenChanged,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
  type Auth,
} from 'firebase/auth'

let auth: Auth | null = null

export function initFirebase(config: FirebaseOptions): void {
  if (auth) return
  if (!config.apiKey || !config.projectId) {
    console.error('Firebase sign-in is on but the server sent no Firebase web config (FIREBASE_* settings).')
  }
  auth = getAuth(initializeApp(config))
}

function a(): Auth {
  if (!auth) throw new Error('Firebase is not set up on this server.')
  return auth
}

function friendly(e: unknown): Error {
  const code = (e as { code?: string }).code ?? ''
  if (code.includes('invalid-credential') || code.includes('wrong-password') || code.includes('user-not-found'))
    return new Error("That email and password don't match.")
  if (code.includes('email-already-in-use')) return new Error('That email already has an account. Sign in instead.')
  if (code.includes('weak-password')) return new Error('Use a password of at least 6 characters.')
  if (code.includes('invalid-email')) return new Error("That doesn't look like an email address.")
  if (code.includes('too-many-requests')) return new Error('Too many tries. Wait a minute and try again.')
  if (code.includes('popup-closed') || code.includes('cancelled-popup')) return new Error('Google sign-in was closed before it finished.')
  if (code.includes('popup-blocked')) return new Error('The browser blocked the Google window. Allow pop-ups for this site and try again.')
  if (code.includes('operation-not-allowed')) return new Error('This sign-in method is not switched on yet. Ask your manager.')
  if (code.includes('unauthorized-domain')) return new Error('This web address is not allowed for sign-in yet. Ask your manager.')
  return new Error('Sign-in failed. Check your connection and try again.')
}

export async function signIn(email: string, password: string): Promise<void> {
  try {
    await signInWithEmailAndPassword(a(), email, password)
  } catch (e) {
    throw friendly(e)
  }
}

export async function signUp(name: string, email: string, password: string): Promise<void> {
  try {
    const cred = await createUserWithEmailAndPassword(a(), email, password)
    if (name) await updateProfile(cred.user, { displayName: name })
  } catch (e) {
    throw friendly(e)
  }
}

export async function signInWithGoogle(): Promise<void> {
  try {
    await signInWithPopup(a(), new GoogleAuthProvider())
  } catch (e) {
    throw friendly(e)
  }
}

export async function resetPassword(email: string): Promise<void> {
  try {
    await sendPasswordResetEmail(a(), email)
  } catch (e) {
    throw friendly(e)
  }
}

export const signOutUser = () => (auth ? signOut(auth) : Promise.resolve())

/** Current ID token; Firebase refreshes it before it expires. */
export async function idToken(): Promise<string | null> {
  return auth?.currentUser ? auth.currentUser.getIdToken() : null
}

export function displayName(): string {
  return auth?.currentUser?.displayName ?? ''
}

export function onSignedIn(cb: (signedIn: boolean) => void): () => void {
  return onIdTokenChanged(a(), (u) => cb(Boolean(u)))
}

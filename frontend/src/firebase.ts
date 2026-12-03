// Firebase Auth (only loaded when the server runs AUTH_MODE=firebase).
// Config comes from Vite env vars: copy frontend/.env.example to frontend/.env.local.
import { initializeApp } from 'firebase/app'
import { getAuth, onIdTokenChanged, signInWithEmailAndPassword, signOut } from 'firebase/auth'

const config = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
}

if (!config.apiKey || !config.projectId) {
  console.error('Firebase sign-in is on but VITE_FIREBASE_* settings are missing (see frontend/.env.example).')
}

const auth = getAuth(initializeApp(config))

export async function signIn(email: string, password: string): Promise<void> {
  try {
    await signInWithEmailAndPassword(auth, email, password)
  } catch (e) {
    const code = (e as { code?: string }).code ?? ''
    throw new Error(
      code.includes('invalid-credential') || code.includes('wrong-password') || code.includes('user-not-found')
        ? "That email and password don't match."
        : code.includes('too-many-requests')
          ? 'Too many tries. Wait a minute and try again.'
          : 'Sign-in failed. Check your connection and try again.',
    )
  }
}

export const signOutUser = () => signOut(auth)

/** Current ID token; Firebase refreshes it before it expires. */
export async function idToken(): Promise<string | null> {
  return auth.currentUser ? auth.currentUser.getIdToken() : null
}

export function onSignedIn(cb: (signedIn: boolean) => void): () => void {
  return onIdTokenChanged(auth, (u) => cb(Boolean(u)))
}

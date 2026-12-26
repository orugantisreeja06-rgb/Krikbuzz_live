"use client";

import Link from "next/link";
import { clearToken } from "@/lib/auth";
import { useAuthUser } from "@/hooks/useAuthUser";

export function Navbar() {
  const user = useAuthUser();

  function signOut() {
    clearToken();
  }

  return (
    <header className="site-header">
      <nav className="nav-shell" aria-label="Main navigation">
        <Link href="/" className="brand">
          <span className="brand-mark" aria-hidden="true">K</span>
          <span>Krikbuzz <strong>Live</strong></span>
        </Link>
        <ul className="nav-links">
          <li><Link href="/match/demo">Live match</Link></li>
          <li><Link href="/admin">Admin</Link></li>
          {user ? (
            <>
              <li className="nav-user" aria-label={`Signed in as ${user.name}`}>
                {user.name}
              </li>
              <li>
                <button className="nav-logout" onClick={signOut}>Log out</button>
              </li>
            </>
          ) : (
            <>
              <li><Link href="/login">Log in</Link></li>
              <li>
                <Link className="nav-signup" href="/signup">Sign up</Link>
              </li>
            </>
          )}
        </ul>
      </nav>
    </header>
  );
}

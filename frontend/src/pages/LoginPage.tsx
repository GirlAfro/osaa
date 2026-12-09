import { useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { Navbar } from "../components/Navbar";

export function LoginPage() {
  const { login, user, mustChangePassword, loginMessage } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const expired = new URLSearchParams(location.search).get("expired") === "1";

  if (user) {
    navigate(user.role === "admin" ? "/users" : "/", { replace: true });
    return null;
  }
  if (mustChangePassword) {
    navigate("/change-password", { replace: true });
    return null;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      const signedInUser = await login(username, password);
      if (signedInUser) navigate(signedInUser.role === "admin" ? "/users" : "/", { replace: true });
      else navigate("/change-password", { replace: true });
    } catch (loginError) {
      setError(loginError instanceof Error ? loginError.message : "Unable to sign in");
    }
  }

  return (
    <>
      <Navbar />
      <main className="login-main">
        <div className="container">
          <section className="panel login-card">
            <h1>Please sign in</h1>
            {(expired || loginMessage) && (
              <div className="alert alert-info">
                {loginMessage ??
                  "Your session expired after 15 minutes of inactivity. Please sign in again."}
              </div>
            )}
            {error && <div className="alert alert-danger">{error}</div>}
            <form onSubmit={submit}>
              <div className="form-group">
                <label htmlFor="username">Email or username</label>
                <input
                  id="userame"
                  name="username"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="username"
                  required
                />
              </div>
              <div className="form-group">
                <label htmlFor="password">Password</label>
                <input
                  id="password"
                  name="password"
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                />
              </div>
              <button className="btn btn-primary btn-block" type="submit">
                Sign in
              </button>
            </form>
          </section>
        </div>
      </main>
    </>
  );
}

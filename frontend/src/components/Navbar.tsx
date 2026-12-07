import { NavLink } from 'react-router-dom'

import type { User } from '../auth/types'

type NavbarProps = { user?: User | null; onSignOut?: () => void }

export function Navbar({ user, onSignOut }: NavbarProps) {
  const landingPath = user?.role === 'admin' ? '/users' : '/'
  return (
    <nav className="navbar">
      <div className="navbar-inner">
        <a className="brand" href={user ? landingPath : '/login'}>OSAA</a>
        {user && <ul className="nav-links"><li><NavLink to={landingPath} end>{user.role === 'admin' ? 'Users' : 'Engagements'}</NavLink></li>{user.role === 'admin' && <li><NavLink to="/audit">System audit</NavLink></li>}</ul>}
        {user && <div className="navbar-user"><span>{user.full_name}</span><span className="user-role">{user.role.replace('_', ' ')}</span><button className="sign-out" type="button" onClick={onSignOut}>Sign out</button></div>}
      </div>
    </nav>
  )
}

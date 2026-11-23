# UI style: Bootstrap 3 (2013) look

Plain CSS in `frontend/src/styles.css`. Do not use Bootstrap or any UI library.
No icon library, no animations.

## Tokens

--bg:#eee; --text:#333; --border:#ddd; --link:#265a88;
--primary:#337ab7; --success:#3d8b3d; --danger:#c9302c;
--warning:#f0ad4e (dark text on it); --info:#1f7a99.

## Type and layout

- Font: "Helvetica Neue", Helvetica, Arial, sans-serif; 14px; line-height 1.43.
- Container: max-width 1170px, centered, 15px side padding.
- Breadcrumb bar: #f5f5f5, 4px radius, 8px 15px padding.
- Page header: h1 30px weight 500 with a small grey subtitle, 1px bottom border.

## Navbar

50px high, linear-gradient(#3c3c3c, #222), 1px #080808 bottom border.
Brand 18px white at the left, links #cfcfcf (white on hover, active link on
#080808), user name and Sign out at the right.

## Components

- Tabs: classic nav-tabs (active tab white with border, link colour otherwise).
- Panels: white, 1px #ddd border, 4px radius, light shadow, grey (#f5f5f5)
  header strip 16px. Stat boxes: panels with a 30px centred number.
- Buttons: 4px radius. Primary = gradient #337ab7 to #265a88, white text.
  Default = white to #e0e0e0, dark text. Danger = #c9302c, white text.
- Inputs: 34px high, 1px #ccc border, 4px radius, blue focus outline. Labels bold.
- Alerts (4px radius): info #d9edf7/#31708f, success #dff0d8/#3c763d,
  warning #fcf8e3/#8a6d3b, danger #f2dede/#a94442.
- Tables: 1px #ddd row borders, striped rows #f9f9f9, bold header with a
  2px bottom border.
- Status labels: small badges, 3px radius, 11px bold uppercase, white text.
  APPROVED success, SUBMITTED info, DRAFT warning (dark text),
  REJECTED danger, PENDING and NO FINDING grey #777.

## Login page

## Login page

Full-width navbar, then a centered white card, 420px wide, 32px padding,
vertically placed about 15% from the top of the page. Heading
"Please sign in" (28px). Fields "Email or username" and "Password": labels
bold 14px, inputs 40px high, 15px text, 16px spacing between fields.
Full-width primary "Sign in" button, 42px high, 16px text.
Info alert only after a session expiry. Nothing else on the card: no
helper text, no notices.

## Navbar sizing

The navbar spans the full page width (not inside the 1170px container).
The brand "OSAA" sits at the far left with 20px left padding, 20px bold
white text. Right-hand items sit at the far right with 20px padding.

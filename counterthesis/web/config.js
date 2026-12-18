// Where the app gets its data.
//
//   mode "live"    talks to the Counterthesis server at apiBase.
//   mode "static"  is a read-only showcase that needs no server: it reads JSON
//                  fixtures from ./demo-data/ and replays recorded run events.
//
// See README.md in this directory for the fixture file convention.
export default { mode: "live", apiBase: "/api" };

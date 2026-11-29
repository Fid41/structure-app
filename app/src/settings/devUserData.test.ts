// STRUCTURE_APP_USER_DATA (development only): test runs of the app keep their own userData.
import { tmpdir } from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { devUserDataFolder, USER_DATA_ENV } from "./devUserData";

const FOLDER = path.join(tmpdir(), "structure-check");

describe("devUserDataFolder", () => {
  it("uses the folder in a development build", () => {
    expect(devUserDataFolder({ [USER_DATA_ENV]: FOLDER }, false)).toBe(FOLDER);
    expect(devUserDataFolder({ [USER_DATA_ENV]: `  ${FOLDER}  ` }, false)).toBe(FOLDER);
  });

  it("is ignored in a packaged app, when unset, empty or relative", () => {
    expect(devUserDataFolder({ [USER_DATA_ENV]: FOLDER }, true)).toBeNull();
    expect(devUserDataFolder({}, false)).toBeNull();
    expect(devUserDataFolder({ [USER_DATA_ENV]: " " }, false)).toBeNull();
    expect(devUserDataFolder({ [USER_DATA_ENV]: path.join("temp", "check") }, false)).toBeNull();
  });
});

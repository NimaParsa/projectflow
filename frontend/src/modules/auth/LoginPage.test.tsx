import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "../../locales";
import LoginPage from "./LoginPage";

vi.mock("../../api/auth", () => ({ login: vi.fn() }));
import { login } from "../../api/auth";

describe("LoginPage", () => {
  beforeEach(async () => { await i18n.changeLanguage("en"); vi.clearAllMocks(); });

  it("validates required fields without calling the API", async () => {
    render(<MemoryRouter><LoginPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(screen.getAllByText("This field is required.").length).toBe(2));
    expect(login).not.toHaveBeenCalled();
  });

  it("shows an error when credentials are rejected", async () => {
    vi.mocked(login).mockRejectedValue(new Error("401"));
    render(<MemoryRouter><LoginPage /></MemoryRouter>);
    await userEvent.type(screen.getByLabelText("Username"), "nima");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("submits credentials to the login API", async () => {
    vi.mocked(login).mockResolvedValue({ id: "1", username: "nima" } as never);
    render(<MemoryRouter><LoginPage /></MemoryRouter>);
    await userEvent.type(screen.getByLabelText("Username"), "nima");
    await userEvent.type(screen.getByLabelText("Password"), "secret");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(login).toHaveBeenCalledWith("nima", "secret"));
  });
});

return {
  {
    "mason-org/mason.nvim",
    opts = {
      ensure_installed = {
        "stylua",
        "lua-language-server",
        "marksman",
        "rust-analyzer",
        "ty",
      },
    },
  },
}

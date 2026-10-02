# Code repo for COM3001 (ra02079)

This GitLab repo is a place where you can maintain your code, tracking versions, and gives you a safe backup which we strongly recommend you use.

> [!tip]
> Commit and push regularly. This repo serves as a backup of your work in case something goes wrong. Work not pushed is not saved!

This repo will also allow your supervisor to see your progress. For this year, it is not part of the marking of the project. *It is optional*, however we recommend it as a good practice, to get used to practices in professional development.

> [!warning]
> You must submit **ALL** required deliverables on SurreyLearn; this repo is **NOT** marked.

*Do not store large datasets or artefacts here.* There are some runners available if you want to use CI/CD jobs. Please only keep the artefacts from CI/CD jobs you absolutely need (e.g., just the latest).

## Setting up access

Before you can clone and push, GitLab needs a way to identify you:

- **On the Linux lab machines**, run `/vol/teaching/CSEE/gitlab` to set up access.
- **Elsewhere**, either:
  - add an [SSH key](https://gitlab.surrey.ac.uk/-/user_settings/ssh_keys) to your account ([how to set up SSH keys](https://gitlab.surrey.ac.uk/help/user/ssh.md)) and clone with SSH, or
  - create a [personal access token](https://gitlab.surrey.ac.uk/-/user_settings/personal_access_tokens) with the `read_repository` and `write_repository` scopes ([how to create a token](https://gitlab.surrey.ac.uk/help/user/profile/personal_access_tokens.md)), and use it as your password when cloning with HTTPS.

Then clone this repo with:

```bash
git clone git@gitlab.surrey.ac.uk:csee/com3001/2026-27/com3001-ra02079.git            # SSH
git clone https://gitlab.surrey.ac.uk/csee/com3001/2026-27/com3001-ra02079.git        # HTTPS
```

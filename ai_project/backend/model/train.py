import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, random_split
from torch.optim.lr_scheduler import StepLR
from network import DriverBehaviorModel
from dataset import DriverDataset, get_transforms
import os
import argparse
import time

# ── Default paths ───────────────────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA_DIR = r"C:\Users\om\Downloads\ai_project\ai_project\backend\model\dataset\train"
DEFAULT_SAVE_PATH = os.path.join(SCRIPT_DIR, "trained_model.pth")


def train_model(data_dir, num_epochs=25, batch_size=32, learning_rate=0.001,
                save_path=DEFAULT_SAVE_PATH, patience=5):
    """Train the driver behavior model on a local image dataset.

    Args:
        data_dir:      Path to the training images folder (must contain class sub-folders like c0, c1, …).
        num_epochs:    Number of training epochs.
        batch_size:    Mini-batch size for DataLoader.
        learning_rate: Adam optimiser learning rate.
        save_path:     Where to save the best trained weights (.pth).
        patience:      Early stopping patience — stop if val accuracy doesn't improve for this many epochs.
    """
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"\n{'='*60}")
    print(f"  Driver Behavior Model - Training")
    print(f"{'='*60}")
    print(f"  Device       : {device}")
    print(f"  Data dir     : {data_dir}")
    print(f"  Epochs       : {num_epochs}")
    print(f"  Batch size   : {batch_size}")
    print(f"  Learning rate: {learning_rate}")
    print(f"  Patience     : {patience}")
    print(f"  Save path    : {save_path}")
    print(f"{'='*60}\n")

    # ── Load dataset ────────────────────────────────────────────────────────
    if not os.path.isdir(data_dir):
        print(f"ERROR: Data directory not found → {data_dir}")
        print("Make sure you have the dataset at the path above")
        print("  with sub-folders c0, c1, c2, … c9 containing images.")
        return

    try:
        full_dataset = DriverDataset(data_dir, transform=get_transforms(train=True))
        classes = full_dataset.classes

        if len(full_dataset) == 0:
            print("ERROR: Dataset is empty – no images found. Add .jpg/.png images to class folders.")
            return

        # 80/20 train-val split
        train_size = int(0.8 * len(full_dataset))
        val_size = len(full_dataset) - train_size
        train_dataset, val_dataset = random_split(full_dataset, [train_size, val_size])

        # Use non-augmented transforms for validation
        val_dataset.dataset.transform = get_transforms(train=False)

        train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True, num_workers=0)
        val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False, num_workers=0)

        total_batches = len(train_loader)
        print(f"Loaded {len(train_dataset)} train / {len(val_dataset)} val images")
        print(f"Classes ({len(classes)}): {classes}")
        print(f"Batches per epoch: {total_batches}\n")
    except Exception as e:
        print(f"ERROR loading dataset from {data_dir}: {e}")
        return

    # ── Build model ─────────────────────────────────────────────────────────
    model = DriverBehaviorModel(num_classes=len(classes)).to(device)
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=learning_rate, weight_decay=1e-4)

    # Learning rate scheduler: reduce LR by 0.1x every 7 epochs
    scheduler = StepLR(optimizer, step_size=7, gamma=0.1)

    # ── Training loop with best-model saving & early stopping ───────────────
    best_val_acc = 0.0
    epochs_no_improve = 0

    for epoch in range(num_epochs):
        start = time.time()
        current_lr = optimizer.param_groups[0]['lr']

        # — Train phase —
        model.train()
        running_loss = 0.0
        running_corrects = 0
        for batch_idx, (inputs, labels) in enumerate(train_loader):
            inputs, labels = inputs.to(device), labels.to(device)

            optimizer.zero_grad()
            outputs = model(inputs)
            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()

            running_loss += loss.item() * inputs.size(0)
            _, preds = torch.max(outputs, 1)
            running_corrects += torch.sum(preds == labels.data)

            # Progress indicator every 20 batches
            if (batch_idx + 1) % 20 == 0 or (batch_idx + 1) == total_batches:
                print(f"\r    Training batch [{batch_idx+1}/{total_batches}]", end="", flush=True)

        print()  # newline after progress

        epoch_loss = running_loss / len(train_dataset)
        epoch_acc = running_corrects.double() / len(train_dataset)

        # — Validation phase —
        model.eval()
        val_loss = 0.0
        val_corrects = 0
        with torch.no_grad():
            for inputs, labels in val_loader:
                inputs, labels = inputs.to(device), labels.to(device)
                outputs = model(inputs)
                loss = criterion(outputs, labels)
                val_loss += loss.item() * inputs.size(0)
                _, preds = torch.max(outputs, 1)
                val_corrects += torch.sum(preds == labels.data)

        val_loss = val_loss / len(val_dataset)
        val_acc = val_corrects.double() / len(val_dataset)
        elapsed = time.time() - start

        # Step the scheduler
        scheduler.step()

        # — Logging —
        improved = ""
        if val_acc > best_val_acc:
            best_val_acc = val_acc
            epochs_no_improve = 0
            torch.save(model.state_dict(), save_path)
            improved = "  ★ BEST — saved!"
        else:
            epochs_no_improve += 1

        print(f"  Epoch [{epoch+1:>{len(str(num_epochs))}}/{num_epochs}]  "
              f"LR: {current_lr:.6f}  |  "
              f"Train Loss: {epoch_loss:.4f}  Acc: {epoch_acc:.4f}  |  "
              f"Val Loss: {val_loss:.4f}  Acc: {val_acc:.4f}  |  "
              f"{elapsed:.1f}s{improved}")

        # — Early stopping —
        if epochs_no_improve >= patience:
            print(f"\n  Early stopping triggered — no improvement for {patience} epochs.")
            break

    # ── Done ────────────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"  Training complete!")
    print(f"  Best Val Accuracy : {best_val_acc:.4f}")
    print(f"  Model saved       → {save_path}")
    print(f"{'='*60}\n")


# ── CLI entry-point ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Train the Driver Behavior CNN on a local image dataset."
    )
    parser.add_argument("--data-dir", type=str, default=DEFAULT_DATA_DIR,
                        help=f"Path to training images (default: {DEFAULT_DATA_DIR})")
    parser.add_argument("--epochs", type=int, default=25,
                        help="Number of training epochs (default: 25)")
    parser.add_argument("--batch-size", type=int, default=32,
                        help="Mini-batch size (default: 32)")
    parser.add_argument("--lr", type=float, default=0.001,
                        help="Learning rate (default: 0.001)")
    parser.add_argument("--patience", type=int, default=5,
                        help="Early stopping patience (default: 5)")
    parser.add_argument("--save-path", type=str, default=DEFAULT_SAVE_PATH,
                        help=f"Where to save the trained .pth file (default: {DEFAULT_SAVE_PATH})")

    args = parser.parse_args()

    train_model(
        data_dir=args.data_dir,
        num_epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        save_path=args.save_path,
        patience=args.patience,
    )
